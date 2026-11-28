import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/svelte'
import Personalization from '../../src/routes/personality/+page.svelte'
import { apiGet, apiPost } from '$lib/api.js'

vi.mock('$lib/api.js',()=>({apiGet:vi.fn(),apiPost:vi.fn()}))
const settings={
  personality_enabled:true, emotion_enabled:true, desktop_emotion_enabled:false,
  mood_ring_enabled:false, mood_ring_light_id:'1',
  calibration_bias:{valence:0,arousal:0,focus:0}
}
const vector={valence:0,arousal:0.4,focus:0.6,confidence:0.8}
const sample={...vector,timestamp:'2026-11-28T12:00:00Z'}
/** @param {any} [report] @param {boolean} [empty] @param {boolean} [unavailableHistory] */
function setup(report={enabled:true,vector,preview_hsv:{hue:1000,sat:120,bri:120}},empty=false,unavailableHistory=false){
  vi.mocked(apiGet).mockImplementation(async path=>{
    if(path==='/api/personality/mood/current')return report
    if(path==='/api/personality/settings')return settings
    if(path==='/api/personality/mood/history?hours=24'){
      if(unavailableHistory)throw Error('unavailable')
      return {count:empty?0:1,samples:empty?[]:[sample]}
    }
    if(path==='/api/personality/calibration/history?limit=20')return {count:1,samples:[]}
    throw Error('Unexpected request '+path)
  })
  vi.mocked(apiPost).mockImplementation(async path=>{
    if(path==='/api/personality/settings')return {...settings,desktop_emotion_enabled:true}
    if(path==='/api/personality/calibration')return {status:'ok',bias:{fit:false,samples_used:1}}
    throw Error('Unexpected write '+path)
  })
}
beforeEach(()=>vi.clearAllMocks())
afterEach(cleanup)

it('qualifies estimates, exposes recorded patterns and never writes on mount',async()=>{
  setup()
  render(Personalization)
  await screen.findByText('Near neutral')
  expect(screen.getByText(/not proof of how you feel/)).toBeInTheDocument()
  expect(screen.getByText('Face confidence')).toBeInTheDocument()
  await screen.findByText('Latest recorded sample')
  expect(screen.getByText(/Recent feedback records \(up to 20\)/)).toBeInTheDocument()
  expect(screen.getByText(/Explore recorded sample strip/)).toBeInTheDocument()
  expect(apiPost).not.toHaveBeenCalled()
})
it('distinguishes unavailable service from off and empty history',async()=>{
  setup({enabled:false,vector:null,reason:'service_unavailable'},true)
  render(Personalization)
  await screen.findByText('The mood service is unavailable.')
  await screen.findByText('No samples recorded in the last 24 hours.')
  expect(screen.getByRole('button',{name:'Use reported estimate'})).toBeDisabled()
  expect(apiPost).not.toHaveBeenCalled()
})
it('retains explicit self-report and preference payloads',async()=>{
  setup()
  render(Personalization)
  await screen.findByText('Near neutral')
  await fireEvent.click(screen.getByRole('button',{name:'Use reported estimate'}))
  expect(apiPost).not.toHaveBeenCalled()
  await fireEvent.click(screen.getByRole('button',{name:'Save my feedback'}))
  await waitFor(()=>expect(apiPost).toHaveBeenCalledWith('/api/personality/calibration',{
    self_valence:0,self_arousal:0.4,self_focus:0.6,
    detected_valence:0,detected_arousal:0.4,detected_focus:0.6,detected_confidence:0.8
  }))
  await screen.findByText(/Saved \(1\/10 until bias fit\)/)
  await fireEvent.click(screen.getByRole('checkbox',{name:/Emotion detection \(desktop\)/}))
  await waitFor(()=>expect(apiPost).toHaveBeenCalledWith('/api/personality/settings',{desktop_emotion_enabled:true}))
  expect(apiPost).toHaveBeenCalledTimes(2)
})
