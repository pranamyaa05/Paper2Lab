import {useState} from 'react';
import type {ScientificAsset} from '../scientific/types';
import {concentration,stoichiometry} from '../scientific/calculations';
import type {CalculationState} from '../diagramStore';
export default function MolecularCalculations({asset,initial,onChange}:{asset:ScientificAsset;initial?:CalculationState;onChange?:(v:CalculationState)=>void}){
 const[mass,setMass]=useState(initial?.mass??1),[volume,setVolume]=useState(initial?.volume??100),[reactant,setReactant]=useState(initial?.reactant??1),[product,setProduct]=useState(initial?.product??1);
 const change=(key:keyof CalculationState,value:number)=>{({mass:setMass,volume:setVolume,reactant:setReactant,product:setProduct}[key])(value);onChange?.({...{mass,volume,reactant,product},[key]:value});};
 const weight=asset.molecular_data?.molar_mass;if(!weight)return null;
 let result;try{result=concentration(mass,weight,volume);}catch{result=null;}
 return <section className="panel apparatus-panel"><h3>Moles and concentration</h3><p>PubChem molar mass: {weight} g/mol. Formula: {asset.molecular_data?.formula}. Treat the compound as a specified component of a mixture; the solvent, density and solubility are not modeled.</p>
 <label>Solute mass (g)<input aria-label="Solute mass (g)" type="number" min="0" max="1000000" step="0.1" value={mass} onChange={e=>change('mass',e.target.valueAsNumber)}/></label>
 <label>Final solution volume (mL)<input aria-label="Final solution volume (mL)" type="number" min="1" max="100000000" value={volume} onChange={e=>change('volume',e.target.valueAsNumber)}/></label>
 <p data-testid="concentration-result">{result?`${result.moles.toPrecision(5)} mol; ${result.molarity.toPrecision(5)} mol/L`:'Enter a valid mass and positive volume.'}</p>
 <h4>Stoichiometric ratio</h4><p>Enter coefficients from an independently balanced equation. One supplied reactant is assumed limiting; this tool does not predict a reaction.</p>
 <label>Reactant coefficient<input aria-label="Reactant coefficient" type="number" min="1" max="20" value={reactant} onChange={e=>change('reactant',e.target.valueAsNumber)}/></label><label>Product coefficient<input aria-label="Product coefficient" type="number" min="1" max="20" value={product} onChange={e=>change('product',e.target.valueAsNumber)}/></label>
 <p data-testid="stoichiometry-result">{result&&Number.isInteger(reactant)&&reactant>0&&reactant<=20&&Number.isInteger(product)&&product>0&&product<=20?`${stoichiometry(result.moles,reactant,product).toPrecision(5)} mol product by the supplied ratio`:'Enter positive integer coefficients up to 20.'}</p></section>;
}
