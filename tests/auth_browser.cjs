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
    const page=await browser.newPage({viewport:{width:390,height:844}});
    let requests=[];
    await page.route('**/api/**',async route=>{
      const request=route.request(),url=new URL(request.url()),path=url.pathname;
      requests.push({path,method:request.method(),authorization:request.headers()['authorization']||''});
      if(path==='/api/config')return route.fulfill({json:{auth_enabled:true,otp_enabled:true,otp_ttl_seconds:300,otp_resend_seconds:60}});
      if(path==='/api/auth/register')return route.fulfill({status:202,json:{ok:true,otp_required:true,email:'fuel.user@example.com'}});
      if(path==='/api/auth/verify-otp')return route.fulfill({json:{access_token:'test-access',refresh_token:'test-refresh',expires_in:3600,user:{email:'fuel.user@example.com'}}});
      if(path==='/api/auth/logout')return route.fulfill({json:{ok:true}});
      if(path==='/api/state')return route.fulfill({json:{vehicles:[],logs:[],prices:[],fuel_types:[],price_sync_runs:[],sync:{}}});
      return route.fulfill({status:404,json:{error:'unexpected request'}});
    });
    await page.goto(`http://127.0.0.1:${address.port}/`,{waitUntil:'domcontentloaded'});
    await page.getByRole('button',{name:'Tạo tài khoản'}).click();
    await page.locator('[name=full_name]').fill('Fuel User');
    await page.locator('[name=username]').fill('fuel_user');
    await page.locator('#signup-fields [name=email]').fill('fuel.user@example.com');
    await page.locator('[name=signup_password]').fill('correct-horse');
    await page.locator('[name=password_confirmation]').fill('correct-horse');
    await page.locator('[name=terms_accepted]').check();
    await page.locator('#auth-submit').click();
    await page.locator('#otp-panel').waitFor({state:'visible'});
    if((await page.locator('#otp-email').innerText())==='fuel.user@example.com')throw new Error('OTP email was not masked');
    await page.locator('.otp-inputs input').first().evaluate(input=>{const clipboard=new DataTransfer();clipboard.setData('text/plain','123456');input.dispatchEvent(new ClipboardEvent('paste',{bubbles:true,clipboardData:clipboard}));});
    const otp=await page.locator('.otp-inputs input').evaluateAll(nodes=>nodes.map(node=>node.value).join(''));
    if(otp!=='123456')throw new Error(`OTP inputs received ${otp}`);
    if(!(await page.locator('#otp-resend').isDisabled()))throw new Error('OTP resend was not delayed');
    await page.locator('#otp-submit').click();
    await page.locator('#app-shell').waitFor({state:'visible'});
    await page.locator('#logout').click();
    await page.locator('#auth-shell').waitFor({state:'visible'});
    await page.setViewportSize({width:1440,height:900});
    await page.evaluate(()=>localStorage.setItem('fuel-auth-session',JSON.stringify({access_token:'restored-access',refresh_token:'restored-refresh',expires_at:Math.floor(Date.now()/1000)+1800,user:{email:'fuel.user@example.com'}})));
    await page.reload({waitUntil:'domcontentloaded'});
    await page.locator('#app-shell').waitFor({state:'visible'});
    const authRequests=requests.filter(row=>row.path.startsWith('/api/auth/'));
    if(authRequests.some(row=>row.path.includes('/auth/v1')))throw new Error('Unexpected direct Supabase Auth request');
    if(!requests.some(row=>row.path==='/api/auth/verify-otp'))throw new Error('OTP verification endpoint was not called');
    if(!requests.some(row=>row.path==='/api/state'&&row.authorization==='Bearer restored-access'))throw new Error('Stored session was not restored');
    console.log(JSON.stringify({ok:true,viewports:['390x844','1440x900'],masked_email:true,otp_paste:true,resend_delayed:true,
      app_opened_after_verify:true,logout_returned_to_login:true,session_restored:true,auth_api_calls:authRequests.map(row=>row.path)}));
  }finally{
    await browser.close();
    await new Promise(resolve=>server.close(resolve));
  }
})().catch(error=>{console.error(error.message);process.exit(1);});
