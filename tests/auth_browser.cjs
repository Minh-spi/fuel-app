const http=require('node:http');
const fs=require('node:fs');
const path=require('node:path');
const {chromium}=require('@playwright/test');

const root=path.resolve(__dirname,'..','public');
const types={'.html':'text/html; charset=utf-8','.js':'text/javascript; charset=utf-8','.css':'text/css; charset=utf-8','.svg':'image/svg+xml'};
const server=http.createServer((req,res)=>{
  const pathname=decodeURIComponent(new URL(req.url,'http://localhost').pathname);
  const file=path.resolve(root,'.'+(pathname==='/'?'/index.html':pathname));
  if(!file.startsWith(root)){res.writeHead(403).end();return;}
  fs.readFile(file,(error,data)=>{if(error){res.writeHead(404).end();return;}res.writeHead(200,{'Content-Type':types[path.extname(file)]||'application/octet-stream'}).end(data);});
});

(async()=>{
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
  const address=server.address();
  const browser=await chromium.launch({channel:'msedge',headless:true});
  try{
    for(const viewport of [{width:390,height:844},{width:1440,height:900}]){
      const page=await browser.newPage({viewport});
      const requests=[];
      await page.route('**/api/**',async route=>{
        const url=new URL(route.request().url());requests.push(url.pathname);
        if(url.pathname==='/api/state')return route.fulfill({json:{vehicles:[],logs:[],prices:[],fuel_types:[],price_sync_runs:[],sync:{}}});
        return route.fulfill({status:404,json:{error:'unexpected request'}});
      });
      await page.goto(`http://127.0.0.1:${address.port}/`,{waitUntil:'domcontentloaded'});
      await page.locator('#app-shell').waitFor({state:'visible'});
      if(await page.locator('#auth-shell').count())throw new Error('Authentication UI is still present');
      if(!requests.includes('/api/state'))throw new Error('App did not load its local state');
      if(requests.some(path=>path.startsWith('/api/auth')))throw new Error('Authentication API was called');
      await page.close();
    }
    console.log(JSON.stringify({ok:true,viewports:['390x844','1440x900'],auth_ui_removed:true,session_not_required:true}));
  }finally{
    await browser.close();
    await new Promise(resolve=>server.close(resolve));
  }
})().catch(error=>{console.error(error.message);process.exit(1);});
