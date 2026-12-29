import { line, paper, rect } from '../ink.js'
import { width, height } from './art.js'

// One sheet of US Letter, landscape. Rotate the top row IN PLACE.
// Only the middle half of the long crease gets cut. Fold using the
// paper edges, even if a printer has scaled the ink to its margins.
export const order=[5,4,3,2,6,7,8,1]

export function impose(pages) {
  const scale=2, w=width*scale, h=height*scale
  if(pages.length!==8||pages.some(p=>p.width!==w||p.height!==h))throw new Error('Incomplete book')
  const c=paper(width*4,height*2,scale)
  rect(c,'white',0,0,width*4,height*2)
  order.forEach((n,i)=>{
    c.save()
    c.translate(width*(i%4+.5),height*(i<4?.5:1.5))
    if(i<4)c.rotate(Math.PI)
    c.drawImage(pages[n-1],-width/2,-height/2,width,height)
    c.restore()
  })
  c.lineCap='butt'
  const marks='#a23228'
  c.setLineDash([9,6])
  line(c,marks,1.6,[width,height,3*width,height])
  c.setLineDash([])
  for(const i of [1,3])line(c,marks,2,[i*width,height-5,i*width,height+5])
  return c.canvas
}

// One fixed page containing only a flat RGB print at 288 dpi. No travel
// fields, document markup, forms or scripts. Only the encoder's bytes vary.
export function pagePDF(image) {
  if(image?.type!=='image/jpeg'||!image.size)throw new Error('No JPEG')
  const data='q\n792 0 0 612 0 0 cm\n/Sheet Do\nQ\n'
  const parts=['%PDF-1.4\n',new Uint8Array([37,224,229,237,235,10])]
  const offsets=[0]
  function object(id,...bits) {
    offsets.push(new Blob(parts).size)
    parts.push(id+' 0 obj\n',...bits,'\nendobj\n')
  }
  object(1,'<< /Type /Catalog /Pages 2 0 R >>')
  object(2,'<< /Type /Pages /Kids [3 0 R] /Count 1 >>')
  object(3,'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 792 612] '+
    '/Resources << /XObject << /Sheet 5 0 R >> >> /Contents 4 0 R >>')
  object(4,'<< /Length '+data.length+' >>\nstream\n'+data+'endstream')
  object(5,'<< /Type /XObject /Subtype /Image /Width 3168 /Height 2448 /ColorSpace /DeviceRGB '+
    '/BitsPerComponent 8 /Filter /DCTDecode /Length '+image.size+' >>\nstream\n',image,'\nendstream')
  const at=new Blob(parts).size
  parts.push('xref\n0 6\n0000000000 65535 f \n')
  for(const pos of offsets.slice(1))parts.push(String(pos).padStart(10,'0')+' 00000 n \n')
  parts.push('trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n'+at+'\n%%EOF\n')
  return new Blob(parts,{type:'application/pdf'})
}

export function fold(pages) {
  const sheet=impose(pages)
  return new Promise((resolve,reject)=>{
    sheet.toBlob(image=>{
      try{resolve(pagePDF(image))}catch(e){reject(e)}
    },'image/jpeg',.96)
  }).finally(()=>{sheet.width=sheet.height=1})
}
