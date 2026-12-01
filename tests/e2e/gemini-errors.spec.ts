import {test,expect} from '@playwright/test';

// Deliberate UI-only failure injection. Live generation evidence is separate.
for(const error of [
 {code:'GEMINI_SCHEMA_REJECTED',message:'Gemini rejected the structured-output schema. No retry or provider fallback was made.'},
 {code:'GEMINI_TEMPORARILY_UNAVAILABLE',message:'Gemini is temporarily unavailable (HTTP 503). No automatic retry or fallback was made. Try again later.'},
])test(`upload exposes ${error.code} and never claims successful generation`,async({page})=>{
 let submissions=0;
 await page.route('**/api/diagram-lab/jobs',route=>{submissions++;return route.fulfill({status:202,json:{job_id:'failure-fixture',access_token:'test-only',status:'queued'}});});
 await page.route('**/api/diagram-lab/jobs/failure-fixture',route=>route.fulfill({json:{job_id:'failure-fixture',status:'failed',progress:0,error,result:null}}));
 await page.goto('/reference/');await page.getByRole('button',{name:'Upload a diagram',exact:true}).click();
 await page.locator('input[type=file]').setInputFiles('public/diagrams/water.png');await page.getByRole('button',{name:'Find my experiment',exact:true}).click();
 await expect(page.locator('.error-message')).toHaveText(error.message);
 await expect(page.getByRole('button',{name:'Open interactive laboratory',exact:true})).toHaveCount(0);
 await expect(page.locator('.analysis-result')).toHaveCount(0);expect(submissions).toBe(1);
 await page.getByRole('button',{name:'Close upload',exact:true}).click();await page.goto('/reference/#/pendulum');
 await expect(page.getByTestId('science-scene')).toBeVisible();
});

for(const failure of [{status:502,body:'<html>Proxy unavailable</html>',expected:'non-JSON response (HTTP 502)'},{status:200,body:'',expected:'empty response (HTTP 200)'}])test(`an ${failure.status} invalid API body produces a useful error`,async({page})=>{
 await page.route('**/api/diagram-lab/jobs',r=>r.fulfill({status:failure.status,contentType:'text/html',body:failure.body}));await page.goto('/reference/');await page.getByRole('button',{name:'Upload a diagram',exact:true}).click();await page.locator('input[type=file]').setInputFiles('public/diagrams/water.png');await page.getByRole('button',{name:'Find my experiment',exact:true}).click();await expect(page.locator('.error-message')).toContainText(failure.expected);await expect(page.locator('.error-message')).not.toContainText('Unexpected end');
});
