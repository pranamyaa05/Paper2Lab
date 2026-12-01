import React from 'react';
import ReactDOM from 'react-dom/client';
import App from './ReferenceApp';
import './reference-styles.css';
import './laboratory.css';
import './diagram-lab.css';
import './core-lab.css';
ReactDOM.createRoot(document.getElementById('root')!).render(<React.StrictMode><App /></React.StrictMode>);

if(import.meta.env.PROD&&'serviceWorker'in navigator){void navigator.serviceWorker.register('/service-worker.js',{scope:'/reference/'}).catch(()=>{/* Offline downloads show an actionable error if unavailable. */});}
