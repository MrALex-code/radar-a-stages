/* StageVigie pagination and opt-in config persistence browser regression. */
const {chromium} = require("playwright");
const {createHash} = require("node:crypto");
const assert = require("node:assert/strict");
const url = process.env.STAGEVIGIE_TEST_URL || "http://127.0.0.1:8767";
const hash = text=>createHash("sha256").update(text).digest("hex");
const current=Array.from({length:250},(_,i)=>({id:hash("current"+i),title:"Stage "+(i%2?"Java":"Python")+" "+i,url:"https://fixture-company.fr/job/"+i,description:"Offre actuelle",source:"Fixture"}));
const previous=Object.fromEntries(Array.from({length:500},(_,i)=>{
  const id=hash("previous"+i);return [id,{id,title:"Stage précédent "+i,url:"https://fixture-company.fr/old/"+i,description:"Offre suivie",source:"Fixture",status:"favorite"}];
}));
const launch=()=>chromium.launch({...(process.env.CHROMIUM_PATH?{executablePath:process.env.CHROMIUM_PATH}:{}),args:["--no-sandbox"]});
(async()=>{
  const browser=await launch();
  try{
    const page=await browser.newPage({viewport:{width:1440,height:900}});
    let api=0;
    page.on("request",r=>{if(r.url().includes("/api/"))api++;});
    await page.addInitScript(saved=>localStorage.setItem("stagevigie-tracking-v1",JSON.stringify(saved)),previous);
    await page.route("**/api/scan",route=>route.fulfill({status:200,json:{offers:current,sources:[{name:"Fixture",status:"ok",total:250,matched:250,message:"Fixture"}],truncated:false}}));
    await page.goto(url);
    assert.equal(api,0);
    assert.equal(await page.locator("#offers article").count(),30);
    assert.match(await page.locator("#pagination-label").textContent(),/1.*30.*500/);
    await page.locator("#next-results").click();
    assert.match(await page.locator("#pagination-label").textContent(),/31.*60.*500/);
    assert.match(await page.locator("#offers h3").first().textContent(),/30$/);
    await page.locator('nav [data-page="sources"]').click();
    await page.locator("#source-name").fill("Fixture");
    await page.locator("#source-url").fill("https://fixture-company.fr/jobs");
    await page.locator("#add-source").click();
    await page.locator("#scan-from-sources").click();
    await page.waitForFunction(()=>document.getElementById("count-offers").textContent==="250");
    assert.equal(await page.locator("#count-tracked").textContent(),"500");
    assert.match(await page.locator("#pagination-label").textContent(),/1.*30.*750/);
    for(let i=0;i<24;i++) await page.locator("#next-results").click();
    assert.match(await page.locator("#pagination-label").textContent(),/721.*750.*750/);
    assert.ok(await page.locator("#next-results").isDisabled());
    assert.match(await page.locator("#offers h3").last().textContent(),/499$/);
    await page.locator("#previous-results").click();
    assert.match(await page.locator("#pagination-label").textContent(),/691.*720.*750/);
    assert.equal(await page.evaluate(()=>document.activeElement.id),"offer-heading");
    await page.locator("#search-results").fill("Python");
    assert.match(await page.locator("#pagination-label").textContent(),/1.*30.*125/);
    assert.equal(await page.locator("#offers article").count(),30);
    await page.locator("#search-results").fill("249");
    assert.equal(await page.locator("#offers article").count(),2); // one current, one tracked
    assert.match(await page.locator("#pagination-label").textContent(),/1.*2.*2/);
    await page.locator("#status-filter").selectOption("favorite");
    assert.equal(await page.locator("#offers article").count(),1);
    await page.locator("#search-results").fill("");
    assert.match(await page.locator("#pagination-label").textContent(),/1.*30.*500/);
    assert.equal(await page.locator("#offers article").count(),30);
    await page.close();

    const configured=await browser.newPage();
    let configApi=0;configured.on("request",r=>{if(r.url().includes("/api/"))configApi++;});
    await configured.goto(url);
    await configured.locator('nav [data-page="sources"]').click();
    await configured.locator("#source-name").fill("Public fixture");
    await configured.locator("#source-url").fill("https://fixture-company.fr/jobs");
    await configured.locator("#add-source").click();
    await configured.locator("#include").fill("Stage, Robotique");
    await configured.reload();
    assert.equal(await configured.locator("#count-sources").textContent(),"0","No automatic source persistence before opt-in");
    await configured.locator('nav [data-page="sources"]').click();
    await configured.locator("#source-name").fill("Public fixture");
    await configured.locator("#source-url").fill("https://fixture-company.fr/jobs");
    await configured.locator("#add-source").click();
    await configured.locator("#include").fill("Stage, Robotique");
    await configured.locator("#save-config-local").click();
    await configured.reload();
    assert.equal(await configured.locator("#count-sources").textContent(),"1");
    assert.equal(await configured.locator("#include").inputValue(),"Stage, Robotique");
    assert.equal(configApi,0);
    await configured.locator('nav [data-page="sources"]').click();
    await configured.locator("#source-name").fill("Suspicious URL");
    await configured.locator("#source-url").fill("https://fixture-company.fr/jobs?token=FAKE");
    await configured.locator("#add-source").click();
    await configured.locator("#save-config-local").click();
    assert.match(await configured.locator("#config-message").textContent(),/paramètre|fragment/i);
    assert.equal(await configured.evaluate(()=>JSON.stringify(localStorage).includes("FAKE")),false);
    const file = Buffer.from(JSON.stringify({
      sources:[{name:"Webhook mistaken for source",url:"https://discord.com/api/webhooks/123/FAKE",type:"rss"}],
      include_keywords:["Stage"],exclude_keywords:[],webhook_url:"https://discord.com/api/webhooks/1/FAKE"
    }));
    await configured.locator("#import-config").setInputFiles({name:"config.json",mimeType:"application/json",buffer:file});
    await configured.locator("#save-config-local").click();
    assert.match(await configured.locator("#config-message").textContent(),/authentification/i);
    assert.equal(await configured.evaluate(()=>JSON.stringify(localStorage).includes("FAKE")),false);
    await configured.locator("#clear-config-local").click();
    await configured.reload();
    assert.equal(await configured.locator("#count-sources").textContent(),"0");
    assert.equal(configApi,0);
    await configured.close();
    console.log("Large dataset pagination, filters, count/range and opt-in settings privacy/restore/delete PASS");
  }finally{await browser.close();}
})().catch(err=>{console.error(err);process.exit(1)});
