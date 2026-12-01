import React from 'react';
import ReactDOM from 'react-dom/client';
import App from './App';
import './styles.css';
import './laboratory.css';
import './diagram-lab.css';
import './core-lab.css';
ReactDOM.createRoot(document.getElementById('root')!).render(<React.StrictMode><App /></React.StrictMode>);

if(import.meta.env.PROD&&'serviceWorker'in navigator){void navigator.serviceWorker.register('/service-worker.js').catch(()=>{/* Offline downloads show an actionable error if unavailable. */});}
