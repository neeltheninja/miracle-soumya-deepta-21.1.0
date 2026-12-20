// Optional browser regression. Arguments: ui/studio.html and a local review dataset JSON.
const fs = require('node:fs'), {pathToFileURL}=require('node:url'),path=require('node:path');
const assert=require('node:assert/strict'),{chromium}=require('playwright');
(async()=>{
  const browser=await chromium.launch({headless:true});
  try{
    const data=JSON.parse(fs.readFileSync(process.argv[3],'utf8'));
    const here=pathToFileURL(path.resolve(process.argv[2])).href;
    for(const [w,h,readonly] of [[1360,865,false],[390,844,false],[720,850,true]]){
      const page=await browser.newPage({viewport:{width:w,height:h}});const issues=[];
      page.on('pageerror',error=>issues.push(error.message));
      await page.addInitScript(({data,readonly})=>{window.answers=[];window.frameo={ready:Promise.resolve({data,answers:[],title:'Test',version:1,readOnly:readonly}),setAnswers:x=>window.answers=x}},{data,readonly});
      await page.goto(here);await page.waitForFunction(()=>document.querySelector('#video').readyState>=2,null,{timeout:12000});
      assert.equal(await page.evaluate(()=>document.body.scrollWidth<=window.innerWidth),true);
      if(readonly){assert(!await page.locator('#play').isVisible());assert(!await page.locator('#note').isVisible());}
      else{
        await page.click('#forward'); await page.waitForFunction(()=>!document.getElementById('video').seeking);
        assert.equal(await page.inputValue('#seek'),'1');await page.click('#back');
        await page.selectOption('#speed','0.5');await page.click('#play');await page.waitForFunction(()=>document.getElementById('video').currentTime>.08);await page.click('#play');
        await page.click('button[data-mode=delta]');assert.equal(await page.getAttribute('#stage','data-mode'),'delta');
        await page.click('button[data-mode=wipe]');
        const p=await page.locator('#stage').boundingBox();await page.mouse.move(p.x+p.width*.5,p.y+p.height*.5);await page.mouse.down();await page.mouse.move(p.x+p.width*.35,p.y+p.height*.4);await page.mouse.up();
        assert(Math.abs(Number(await page.getAttribute('#stage','aria-valuenow'))-35)<2);
        await page.selectOption('#zoom','2');await page.click('#pan');await page.click('#center');
        await page.click('#expand');await page.keyboard.press('Escape');
        await page.fill('#note','Look at the moving edge');await page.click('#flag');assert.equal(await page.evaluate(()=>window.answers.length),1);
        await page.fill('#note','Recheck the edge');assert.equal(await page.evaluate(()=>window.answers[0].note),'Recheck the edge');
        if(data.clips.length>1){await page.click('#next');await page.waitForFunction(()=>document.querySelector('#video').readyState>=2);await page.click('.comment');await page.waitForFunction(()=>document.querySelector('#video').readyState>=2);assert.equal(await page.textContent('#title'),data.clips[0].label)}
        await page.click('#flag');assert.equal(await page.evaluate(()=>window.answers.length),0);
        await page.click('#marks button:last-child');await page.waitForFunction(()=>!document.getElementById('video').seeking);assert.equal(+await page.inputValue('#seek'),data.clips[0].frames-1);
        await page.click('#marks button:first-child');await page.waitForFunction(()=>!document.getElementById('video').seeking);
        if(await page.locator('#swapVariant').isVisible()){const before=await page.textContent('#title');await page.click('#swapVariant');await page.waitForFunction(()=>document.querySelector('#video').readyState>=2);assert.notEqual(await page.textContent('#title'),before);}
      }
      const form=await page.locator('button:not([data-frameo-control]),textarea:not([data-frameo-control]),select:not([data-frameo-control]),input:not([data-frameo-control])').count();assert.equal(form,0);
      if(!readonly) {
        const first=data.clips[0],mark={id:`${first.id}:${first.revision}:0`,frame:0,clip:first.id,label:first.label,revision:first.revision,digest:first.delivery_sha256,redo:true,note:'saved'};
        await page.evaluate(({data,mark})=>init(data,[mark,{...mark,digest:'stale'}],false),{data,mark});
        await page.waitForFunction(()=>!document.getElementById('flag').disabled);
        assert.equal(await page.inputValue('#note'),'saved');assert.equal(await page.textContent('#count'),'1');
        await page.click('#flag');assert.equal(await page.evaluate(()=>window.answers.length),0);
      }
      assert.deepEqual(issues,[]); console.log('browser checks',w,h,'readOnly',readonly,'OK');
      if(process.env.SCREEN_DIR)await page.screenshot({path:path.join(process.env.SCREEN_DIR,`viewer-${w}.png`),fullPage:true});
      await page.close();
    }
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
