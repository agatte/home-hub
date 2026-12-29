// The same HTML is reachable by its download URL. Only a saved local file
// offers the action. Never check device permission while opening the book.
export function localPosition(page) {
  if(page.location.protocol!=='file:')return undefined
  return (event,done)=>{
    try{
      if(!event.isTrusted || page.location.protocol!=='file:' || !page.isSecureContext ||
        !page.navigator.geolocation){
        done(null)
        return
      }
      page.navigator.geolocation.getCurrentPosition(done,()=>done(null),{
        maximumAge:0, timeout:12000, enableHighAccuracy:false
      })
    }catch{done(null)}
  }
}
