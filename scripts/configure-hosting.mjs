// Write reviewable Vercel proxy configuration; never deploy or create resources.
import {writeFileSync} from 'node:fs';
const target=process.argv[2];
if(!target)throw new Error('Usage: node scripts/configure-hosting.mjs https://YOUR-API-DOMAIN');
const url=new URL(target);if(url.protocol!=='https:'||url.username||url.password||url.pathname!=='/'||url.search||url.hash)throw new Error('Use a public HTTPS API origin without a path or credentials.');
writeFileSync('vercel.json',JSON.stringify({buildCommand:'npm run build',outputDirectory:'dist',rewrites:[{source:'/api/:path*',destination:url.origin+'/api/:path*'}],headers:[{source:'/service-worker.js',headers:[{key:'Cache-Control',value:'no-cache'}]}]},null,2)+'\n');
console.log('Wrote vercel.json for review. No deployment was started.');
