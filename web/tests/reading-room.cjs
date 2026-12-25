// Requires Playwright, Python project environment and a built web/dist.
// Run from web with node tests/reading-room.cjs. Only loopback traffic is allowed.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const { spawn } = require("node:child_process");
const { mkdtempSync } = require("node:fs");
const { tmpdir } = require("node:os");
const path = require("node:path");
const root = path.resolve(__dirname, "../..");
const python = path.join(root, ".venv", process.platform === "win32" ? "Scripts/python.exe" : "bin/python");
const dir = mkdtempSync(path.join(tmpdir(), "book-adalat-smoke-"));
const server = spawn(python, ["-c", `
import socket,os,uvicorn
s=socket.socket()
s.bind(("127.0.0.1",0))
port=s.getsockname()[1]
os.environ["PUBLIC_ORIGIN"]=f"http://127.0.0.1:{port}"
from book_adalat.main import app
print(port, flush=True)
uvicorn.Server(uvicorn.Config(app, log_level="warning")).run(sockets=[s])
`], { cwd:dir, stdio:["ignore","pipe","inherit"], env:{
  PATH:process.env.PATH, SystemRoot:process.env.SystemRoot, TEMP:dir, TMP:dir,
  DATA_DIR:dir, PROVIDER_MODE:"fake", APP_ENV:"local", RATE_LIMIT_CASES_PER_SESSION_HOUR:"50",
  RATE_LIMIT_SESSIONS_PER_IP_HOUR:"50", PYTHONPATH:path.join(root,"src"),
}});
async function run() {
  const port = await new Promise((resolve,reject)=>{
    server.stdout.once("data", data => resolve(Number(data.toString().trim())));
    server.once("error",reject);
    server.once("exit",()=>reject(Error("Local test server stopped")));
  });
  const origin = "http://127.0.0.1:"+port;
  const browser = await chromium.launch({executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH});
  try {
    const page = await browser.newPage();
    page.setDefaultTimeout(9000);
    const errors = [];
    page.on("pageerror", e=>errors.push(e.message));
    await page.route("**/*", route => route.request().url().startsWith(origin+"/") ?
      route.continue() : route.abort());
    const cards = require("../../samples/quick.json");
    const keys = [];
    await page.route("**/api/v1/cases/quick", async route=>{
      keys.push(route.request().headers()["idempotency-key"]);
      if(keys.length===1) {
        await route.fetch();
        await route.abort();
      } else await route.continue();
    });
    await page.goto(origin+"/app");
    await page.getByText(/Connected to local practice/).waitFor();
    await page.locator(".room-chip").nth(1).click();
    await page.getByText(cards[1].question,{exact:true}).first().waitFor();
    assert.ok(keys[0] && keys[0]===keys[1]);
    await page.locator("#wb-quick-ans").fill("The survey missed people who cannot visit on weekdays.");
    let polls=0;
    await page.route("**/api/v1/cases/*", async route=>{
      if(route.request().method()==="GET" && ++polls===1) return route.abort();
      return route.continue();
    });
    await page.getByRole("button",{name:/Get feedback/}).click();
    await page.locator(".wb-phase-pill").getByText("Feedback ready").or(page.getByText("Feedback ready",{exact:true})).first().waitFor();
    assert.ok(polls>=2);
    await page.evaluate(() => {
      window.revoked = [];
      const revoke = URL.revokeObjectURL.bind(URL);
      URL.revokeObjectURL = url => {window.revoked.push(url); revoke(url)};
    });
    await page.getByText("Listen to feedback",{exact:true}).click();
    const play = page.getByText("Play audio",{exact:true});
    await play.or(page.locator("audio")).first().waitFor({state:"attached"});
    if (await play.count()) await play.click();
    const clip = await page.locator("audio").getAttribute("src");
    assert.ok(clip.startsWith("blob:"));
    await page.getByText("Delete this reading").click();
    await page.waitForFunction(url => window.revoked.includes(url),clip);
    assert.equal(await page.locator("audio").count(),0);
    await page.goto(origin+"/");
    await page.getByText(/Practice mode ready/).first().waitFor();
    await page.locator(".starter-card").last().evaluate(el=>el.click());
    await page.getByText(cards.at(-1).question,{exact:true}).first().waitFor();
    await page.getByRole("button",{name:/Answer by voice/}).click();
    await page.evaluate(()=>{
      window.stopped=0;
      navigator.mediaDevices.getUserMedia=async()=>({getTracks:()=>[{stop:()=>window.stopped++}]});
      window.MediaRecorder=class {
        start(){this.state="recording"}
        stop(){this.state="inactive";this.onstop?.()}
      };
    });
    await page.getByRole("button",{name:/Record a short/}).click();
    await page.getByText(/Stop recording/).waitFor();
    await page.locator(".wb-tab").filter({hasText:"HISTORY"}).click();
    await page.waitForFunction(()=>window.stopped===1);
    // A slow case read must never restore a deleted case.
    await page.locator(".wb-tab").filter({hasText:"QUESTION"}).click();
    let releaseRead;
    const hold = new Promise(resolve => { releaseRead=resolve; });
    let sawRead;
    const waiting = new Promise(resolve => { sawRead=resolve; });
    await page.route("**/api/v1/cases/*", async route => {
      if (route.request().method()!=="GET") return route.continue();
      const response=await route.fetch();
      sawRead();
      await hold;
      await route.fulfill({response});
    });
    await page.getByText("Listen to question",{exact:true}).click();
    await Promise.race([waiting,page.waitForTimeout(5000).then(()=>{throw Error("No pending audio poll")})]);
    await page.getByText("Delete this reading").click();
    await page.locator(".room-chip").first().waitFor();
    releaseRead();
    await page.waitForTimeout(300);
    assert.equal(await page.getByText("Delete this reading").count(),0);
    await page.setViewportSize({width:390,height:844});
    await page.route("**/api/v1/session", async route=>{
      const response=await route.fetch();
      const data=await response.json();
      Object.assign(data.capabilities,{provider_mode:"live",paid_available:false,budgets_configured:false});
      await route.fulfill({response,json:data});
    });
    await page.goto(origin+"/app");
    await page.getByText(/Live feedback needs positive/).waitFor();
    await page.goto(origin+"/quest");
    await page.getByText("Linux",{exact:true}).click();
    for(let i=0;i<4;i++) await page.keyboard.press("ArrowDown");
    await page.getByText(/nano .env/).waitFor();
    await page.goto(origin+"/docs");
    await page.locator("main").waitFor();
    assert.deepEqual(errors,[]);
    console.log("PASS exact starters, transport replay, interrupted polling, feedback, audio cleanup, stale reads, budget warnings and mobile setup");
  } finally {
    await browser.close();
  }
}
run().catch(err=>{console.error(err); process.exitCode=1}).finally(()=>server.kill());
