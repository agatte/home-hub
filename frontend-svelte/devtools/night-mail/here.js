// Only the portable file imports this module. Do not probe permission on load.
export function askOnce(event,done) {
  try{
    if(!event.isTrusted || !window.isSecureContext || !navigator.geolocation){
      done(null)
      return
    }
    navigator.geolocation.getCurrentPosition(done,()=>done(null),{
      maximumAge:0, timeout:12000, enableHighAccuracy:false
    })
  }catch{done(null)}
}
