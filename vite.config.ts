import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import {readFileSync,writeFileSync,readdirSync} from 'node:fs';
import {createHash} from 'node:crypto';
function offlineShell(){return {name:'paper2lab-offline-shell',closeBundle(){
 const files=readdirSync('dist/assets').filter(f=>/\.(js|css|woff2?)$/.test(f)).map(f=>'/assets/'+f);
 const base=['/','/index.html','/core/catalog.json','/models/manifest.json','/scientific/catalog.json','/scientific/experiment-templates.json','/scientific/mechanics.json'];
 const fingerprint=createHash('sha256').update(files.join(','));
 for(const path of ['scientific/catalog.json','scientific/experiment-templates.json','core/catalog.json','models/manifest.json'])fingerprint.update(readFileSync('dist/'+path));
 const version=fingerprint.digest('hex').slice(0,16);
 const template=readFileSync('public/service-worker.js','utf8').replace('__SHELL_VERSION__',version).replace(/\/\*__APP_ASSETS__\*\/[\s\S]*?;/,' '+JSON.stringify([...base,...files])+';');
 writeFileSync('dist/service-worker.js',template);
}};}
export default defineConfig({
  plugins: [react(),offlineShell()],
  server: { watch: { ignored: ['**/.local/**','**/test-results/**','**/playwright-report/**','**/assets/blender/**','**/docs/**'] }, proxy: { '/api': { target: process.env.PAPER2LAB_API_TARGET || 'http://127.0.0.1:8000', changeOrigin: true } } },
  build: { chunkSizeWarningLimit: 1200 },
});
