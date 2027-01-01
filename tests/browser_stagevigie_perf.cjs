/* Reproducible StageVigie synthetic UI benchmark, no source traffic. */
const { chromium } = require("playwright");
const { createHash } = require("node:crypto");
const url = process.env.STAGEVIGIE_TEST_URL || "http://127.0.0.1:8767";
const rounds = 3, samples = 9;
const id = value => createHash("sha256").update(value).digest("hex");
function entry(i, cohort) {
  return {id:id(cohort+i), title:"Stage "+(i%2===0?"Python":"Java")+" "+cohort+" "+i,
    url:"https://fixture-company.fr/"+cohort+"/"+i, source:"Fixture "+(i%8),
    description:"Offre fictive pour mesurer le rendu local, sans accès réseau. Développement et ingénierie."};
}
const current = Array.from({length:250}, (_,i)=>entry(i,"current"));
const previous = Object.fromEntries(Array.from({length:500}, (_,i)=>{
  const offer=entry(i,"previous"); return [offer.id,{...offer,status:"favorite"}];
}));
const median = xs => {const a=[...xs].sort((a,b)=>a-b);return a[Math.floor(a.length/2)];};
(async()=>{
  const browser=await chromium.launch({...(process.env.CHROMIUM_PATH?{executablePath:process.env.CHROMIUM_PATH}:{}),args:["--no-sandbox"]});
  const results=[];
  try {
    for(let i=0;i<rounds;i++){
      const page=await browser.newPage({viewport:{width:1440,height:900}});
      await page.addInitScript(data=>localStorage.setItem("stagevigie-tracking-v1",JSON.stringify(data)),previous);
      await page.route("**/api/scan",route=>route.fulfill({status:200,json:{offers:current,sources:[{name:"Fixture",status:"ok",total:250,matched:250,message:"Fixture"}],truncated:false}}));
      await page.goto(url);
      await page.locator('nav [data-page="sources"]').click();
      await page.locator("#source-name").fill("Fixture");
      await page.locator("#source-url").fill("https://fixture-company.fr/jobs");
      await page.locator("#add-source").click();
      await page.locator("#scan-from-sources").click();
      await page.waitForFunction(()=>document.getElementById("count-offers").textContent==="250");
      const measured=await page.evaluate(samples=>{
        const field=document.getElementById("search-results");
        function update(query){
          const start=performance.now();
          field.value=query;field.dispatchEvent(new Event("input",{bubbles:true}));
          const height=document.body.offsetHeight; // force style/layout on updated DOM
          return {ms:performance.now()-start,cards:document.querySelectorAll("#offers article").length,
            nodes:document.querySelectorAll("#offers *").length,height};
        }
        for(let i=0;i<3;i++){update("Python");update("");}
        const broad=[],narrow=[];
        for(let i=0;i<samples;i++){narrow.push(update("Python"));broad.push(update(""));}
        return {broad,narrow};
      },samples);
      const summarize=list=>({median_ms:median(list.map(x=>x.ms)),min_ms:Math.min(...list.map(x=>x.ms)),max_ms:Math.max(...list.map(x=>x.ms)),cards:list.at(-1).cards,nodes:list.at(-1).nodes});
      results.push({round:i+1,broad:summarize(measured.broad),narrow:summarize(measured.narrow)});
      await page.close();
    }
  }finally{await browser.close();}
  console.log(JSON.stringify({browser:"Chromium 158",viewport:"1440x900",current:250,tracked:500,rounds,samples,results},null,2));
})().catch(err=>{console.error(err);process.exit(1)});
