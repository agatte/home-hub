import { afterEach, describe, expect, it, vi } from 'vitest'
import page from '../../static/night-mail/post/index.html?raw'
import { helm } from '../../static/night-mail/ferry/helm.js'
import { crossing } from '../../static/night-mail/ferry/crossing.js'
import { roomPose, theatre } from '../../static/night-mail/ferry/theatre.js'

// Keep the real controller and timing. No graphics context is needed here.
vi.mock('../../static/night-mail/ferry/landscape.js', () => ({
  landscape: () => ({paint() {},box:{}}), seam: () => ({}), storybook: () => () => {}
}))

afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

describe('Crossing controls', () => {
  it('keeps Space on a focused berth and sends with Enter on the helm', () => {
    const doc = new DOMParser().parseFromString(page, 'text/html')
    vi.stubGlobal('document',doc)
    const send=vi.fn(), move=vi.fn()
    const pilot=helm(move,send)
    const game=crossing('12321')
    game.move(0,0)
    pilot.adjust(game.state())
    const preventDefault=vi.fn()
    const side=doc.querySelector('#quay-right button')
    pilot.keys({key:' ',target:side,preventDefault})
    expect(send).not.toHaveBeenCalled()
    expect(preventDefault).not.toHaveBeenCalled()
    pilot.keys({key:'Enter',target:doc.querySelector('#cast'),preventDefault})
    expect(send).toHaveBeenCalledOnce()
    expect(preventDefault).toHaveBeenCalledOnce()
  })

  it('answers every visit, including reopening the same room with motion off', () => {
    const reply=vi.fn()
    const sound={setAwake:vi.fn(),setCruising:vi.fn(),cue:vi.fn()}
    const canvas={getContext:()=>({setTransform:vi.fn()}),clientHeight:720,clientWidth:1080}
    const observe=vi.fn(), disconnect=vi.fn()
    vi.stubGlobal('ResizeObserver',class {observe=observe;disconnect=disconnect})
    vi.spyOn(document,'hidden','get').mockReturnValue(false)
    const stage=theatre(canvas,sound,vi.fn(),reply,vi.fn())
    const same={}
    stage.start(true)
    for(let i=0;i<3;i++){
      stage.show('rooms',same,null)
      stage.knock(1)
      stage.knock(2)
      stage.hold(true)
      stage.hold(false)
    }
    expect(reply.mock.calls).toEqual([[3],[3],[3]])
    expect(roomPose(2,.7).count).toBe(0)
    expect(roomPose(2,.8).count).toBe(1)
    expect(roomPose(2,1.4).count).toBe(2)
    expect(roomPose(2,2).count).toBe(3)
    stage.stop()
    expect(disconnect).toHaveBeenCalledOnce()
    expect(sound.setAwake).toHaveBeenLastCalledWith(false)
  })
})
