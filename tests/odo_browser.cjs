const {chromium}=require('@playwright/test');

(async()=>{
  const browser=await chromium.launch({channel:'msedge',headless:true});
  try{
    const page=await browser.newPage();
    await page.goto('http://127.0.0.1:8129',{waitUntil:'domcontentloaded'});
    await page.evaluate(()=>{document.querySelector('#auth-shell').hidden=true;document.querySelector('#app-shell').hidden=false;document.querySelector('#log-dialog').showModal();});
    await page.locator('#camera-open').click();
    const data=await page.evaluate(()=>{const c=document.createElement('canvas');c.width=1000;c.height=400;const x=c.getContext('2d');x.fillStyle='#777';x.fillRect(0,0,c.width,c.height);x.translate(500,200);x.rotate(-18*Math.PI/180);x.fillStyle='#050505';x.fillRect(-420,-100,570,200);x.fillStyle='#fff';x.font='bold 130px monospace';x.fillText('18443',-400,40);x.fillStyle='#fff';x.fillRect(165,-100,120,200);x.fillStyle='#111';x.fillText('5',170,40);return c.toDataURL('image/png').split(',')[1];});
    const geometry=await page.evaluate(()=>{const c=document.createElement('canvas');c.width=1000;c.height=400;const x=c.getContext('2d');x.fillStyle='#777';x.fillRect(0,0,c.width,c.height);x.translate(500,200);x.rotate(-18*Math.PI/180);x.fillStyle='#050505';x.fillRect(-420,-100,570,200);x.fillStyle='#fff';x.font='bold 130px monospace';x.fillText('18443',-400,40);x.fillStyle='#fff';x.fillRect(165,-100,120,200);x.fillStyle='#111';x.fillText('5',170,40);const image=x.getImageData(0,0,1000,400),found=window.OdoVision.detect(image);return{angle:found?.angle||null,digits:found?.row.length||0,split:found?!!window.OdoVision.straighten(c,found).odoSplitX:false};});
    await page.locator('#photo-file').setInputFiles({name:'odo-synthetic.png',mimeType:'image/png',buffer:Buffer.from(data,'base64')});
    const started=Date.now();await page.locator('#read-odo').click();
    await page.locator('#ocr-result').waitFor({state:'visible',timeout:60000});
    console.log(JSON.stringify({geometry,value:await page.locator('#ocr-number').inputValue(),status:await page.locator('#ocr-status').innerText(),preview:await page.locator('#odo-preview').count(),decimal_choices:await page.locator('#ocr-options button').count(),elapsed_ms:Date.now()-started}));
  }finally{await browser.close();}
})().catch(error=>{console.error(error.message);process.exit(1);});
