import {expect,it} from 'vitest';
import {concentration,stoichiometry} from './calculations';
it('converts mass and mL to moles and mol/L',()=>{const c=concentration(18.015,18.015,500);expect(c.moles).toBeCloseTo(1,12);expect(c.molarity).toBeCloseTo(2,12);});
it('uses balanced-equation coefficients without inventing a reaction',()=>{expect(stoichiometry(3,2,3)).toBe(4.5);expect(()=>stoichiometry(3,0,2)).toThrow();expect(()=>concentration(1,18,0)).toThrow();});
