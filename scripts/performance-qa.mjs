import { chromium } from '@playwright/test';
import { writeFile, mkdir } from 'node:fs/promises';
const base=process.env.PLAYWRIGHT_BASE_URL||'http://127.0.0.1:5174';
const browser=await chromium.launch({headless:true,executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE});
const page=await browser.newPage({viewport:{width:1440,height:1000}}),report={environment:'Headless Chromium; not a physical laptop GPU benchmark',models:[],scenes:[]};
try{
  await page.goto(`${base}/#/pendulum`);
  report.models=await page.evaluate(async()=>{
    const {simulate}=await import('/src/science/models.ts');
    const ids=['pendulum','indicator','neuron'],samples=[];
    for(const id of ids){simulate(id);const times=[];for(let i=0;i<9;i++){const start=performance.now();simulate(id);times.push(performance.now()-start);}times.sort((a,b)=>a-b);samples.push({id,medianSolveMs:Math.round(times[4]*100)/100,maxSolveMs:Math.round(times[8]*100)/100});}
    return samples;
  });
  for(const id of ['pendulum','indicator','neuron']){
    await page.goto(`${base}/#/${id}`);const scene=page.getByTestId('science-scene').first();await scene.scrollIntoViewIfNeeded();await page.waitForTimeout(1000);
    const first=Number(await scene.getAttribute('data-frames'));await page.waitForTimeout(700);const second=Number(await scene.getAttribute('data-frames'));
    report.scenes.push({id,idleFramesIn700ms:second-first,drawCalls:Number(await scene.getAttribute('data-draw-calls')),triangles:Number(await scene.getAttribute('data-triangles'))});
  }
  await mkdir('.local',{recursive:true});await writeFile('.local/performance-upgrade.json',JSON.stringify(report,null,2));console.log(JSON.stringify(report,null,2));
}finally{await browser.close();}
