export function concentration(massGrams:number,molarMass:number,volumeMl:number){
 if(![massGrams,molarMass,volumeMl].every(Number.isFinite)||massGrams<0||molarMass<=0||volumeMl<=0)throw new Error('Use nonnegative mass and positive molar mass and volume.');
 const moles=massGrams/molarMass;return {moles,molarity:moles/(volumeMl/1000)};
}
export function stoichiometry(moles:number,reactantCoefficient:number,productCoefficient:number){
 if(!Number.isFinite(moles)||moles<0||![reactantCoefficient,productCoefficient].every(n=>Number.isInteger(n)&&n>0&&n<=20))throw new Error('Use nonnegative moles and positive integer coefficients up to 20.');
 return moles*productCoefficient/reactantCoefficient;
}
