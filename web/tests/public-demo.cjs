// Exercise the built site with no backend and no provider access.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const path = require("node:path");
const fs = require("node:fs");
const cards = require("../../samples/quick.json");
const root = path.resolve(__dirname,"../dist");
const images = path.resolve(__dirname,"../../docs/images");
const origin = "https://book-adalat.test";
(async()=>{
  const browser = await chromium.launch({executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH});
  try {
    const page=await browser.newPage({viewport:{width:1376,height:940},reducedMotion:"reduce"});
    page.setDefaultTimeout(5000);
    const errors=[];
    page.on("pageerror",e=>errors.push(e.message));
    await page.route("**/*",route=>{
      const req=route.request(), url=new URL(req.url());
      if(["fetch","xhr"].includes(req.resourceType())) errors.push(url.pathname);
      if(url.origin!==origin) return route.abort();
      return route.fulfill({path:path.join(root,req.isNavigationRequest()?"index.html":url.pathname)});
    });
    async function capture(name){
      if(!process.env.UPDATE_SCREENSHOTS)return;
      fs.mkdirSync(images,{recursive:true});
      await page.waitForTimeout(700);
      await page.screenshot({path:path.join(images,name+".png"),animations:"disabled"});
    }
    await page.addInitScript(()=>{
      window.spoken=[];
      Object.defineProperty(window,"speechSynthesis",{value:{
        getVoices:()=>[],cancel:()=>{},speak:line=>{window.spoken.push(line.text);line.onend();}
      }});
    });
    await page.goto(origin);
    await page.getByText(/Try a book trial/).waitFor();
    await capture("home");
    await page.getByText(/Open starter card/).click();
    const plea=page.locator("#plea");
    await plea.waitFor();
    await page.getByText(cards[0].question,{exact:true}).waitFor();
    await capture("court");
    assert.deepEqual(await page.evaluate(()=>window.spoken),[]);
    await page.locator(".court-page .court-listen").filter({hasText:"Prosecutor"}).click();
    assert.deepEqual(await page.evaluate(()=>window.spoken),[cards[0].question]);
    await page.getByText(/Give me a clue/).click();
    await plea.fill("She followed because seeing a rabbit check a watch made her curious.");
    await page.locator(".court-page form button").click();
    await page.getByText(cards[0].check,{exact:true}).waitFor();
    await capture("defence");
    await page.getByText(/Next trial/).click();
    await page.reload();
    await page.getByText(cards[1].question,{exact:true}).waitFor();
    assert.equal(await plea.inputValue(),"");
    await page.setViewportSize({width:360,height:800});
    await page.getByRole("button",{name:"हिन्दी"}).click();
    await page.getByText(cards[7].question,{exact:true}).waitFor();
    for(let i=0;i<6;i++){
      await page.locator(".court-tools select").selectOption(String(i));
      await page.getByText(cards[i+6].question,{exact:true}).waitFor();
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),"overflow "+i);
    }
    await page.getByText(/Reset bookmarks/).click();
    await page.getByText(/0\/6 overall/).waitFor();
    await page.getByText(/Set up Sarvam/).first().click();
    await page.locator(".quest-title").waitFor();
    await page.goto(origin+"/docs");
    await page.locator("#local").waitFor();
    await page.goto(origin);
    await page.locator(".starter-card").last().click();
    await page.getByText(cards[5].question,{exact:true}).waitFor();
    await page.locator(".court-tools select").selectOption("3");
    await plea.fill("The story gives a reason.");
    await page.locator(".court-page form button").click();
    await page.getByText(cards[3].check,{exact:true}).waitFor();
    await page.reload();
    await page.getByText(cards[4].question,{exact:true}).waitFor();
    assert.deepEqual(errors,[]);
    console.log("PASS public starters, self-check, resumption, mobile Hindi, reset, setup, handbook, zero API requests");
  } finally { await browser.close(); }
})().catch(e=>{console.error(e); process.exitCode=1;});
