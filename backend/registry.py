from .schemas import PARAMETERS

METADATA = {
    'pendulum': dict(title='Nonlinear pendulum', subject='Physics',
        model='Nonlinear damped pendulum; SciPy RK45, rtol 1e-9, atol 1e-11',
        equations=['theta_ddot = -(g/L) sin(theta) - b theta_dot', 'E = m L² omega²/2 + mgL(1-cos(theta))'],
        units=dict(length='m', mass='kg', gravity='m/s²', angle='degrees', damping='s⁻¹', initialVelocity='rad/s', time='s'),
        initialConditions='theta = signed angle, omega = initialVelocity; 24 s duration',
        limitations=['Point bob, ideal massless rigid suspension, uniform gravity, linear angular damping. Slack-string dynamics and apparatus collisions are not modeled.', 'Small-angle reference is undamped and includes the specified initial angular velocity. Measured period uses the first two downward zero crossings; rotating trajectories may have no measured oscillation period.'],
        validation=['Small-angle reference', 'Mass-independent period', 'Energy conservation', 'Damping dissipation', 'Zero amplitude'],
        visualization=dict(scene='pendulum', primary='angle (degrees)', secondary='energy (J)'),
        source='https://openstax.org/books/university-physics-volume-1/pages/15-4-pendulums'),
    'indicator': dict(title='Phenolphthalein titration', subject='Chemistry',
        model='Dilute strong HCl / NaOH charge balance at 25 °C with water autoionization',
        equations=['H - Kw/H = (n_acid - n_base)/V', 'Kw = 1e-14', 'pink_fraction = 1/(1+10^(9.4-pH))'],
        units=dict(initialVolume='mL', initialConcentration='mol/L', volume='mL', concentration='mol/L', ph='dimensionless'),
        initialConditions='25 mL 0.01 M HCl by default; trace phenolphthalein',
        limitations=['Only fully dissociated dilute HCl / NaOH, additive volumes, immediate mixing.', 'No activity correction, temperature change, buffers or CO2 uptake.', 'Apparent pKa and color are illustrative. High-pH indicator fading is outside the supported range.'],
        validation=['Pure water pH', 'Equivalence pH', 'Volume conservation', 'Acid/base symmetry', 'Dilution', 'Reversibility'],
        visualization=dict(scene='beaker', primary='pH', secondary='added volume (mL)'),
        source='https://pubchem.ncbi.nlm.nih.gov/compound/Phenolphthalein'),
    'neuron': dict(title='Excitable neuron cable', subject='Neuroscience',
        model='24-compartment FitzHugh–Nagumo reaction-diffusion cable; adaptive RK45',
        equations=['du/dt = u-u³/3-v+I+D laplacian(u)', 'dv/dt = (u+0.7-0.8v)/12.5'],
        units=dict(stimulus='model units', time='model units', voltage='normalized u', interval='model time units',stimulusDuration='model time units',stimulusPosition='zero-based compartment index'),
        initialConditions='u=-1.199408, v=(u+0.7)/0.8; sealed boundaries; adjustable pulse at t=5 to three adjacent compartments beginning at stimulusPosition',
        limitations=['Dimensionless reduced model, not mV or ms.', 'Myelin is only an effective coupling proxy: D=1.5 vs 0.5. Not detailed saltatory conduction.', 'No detailed ion channels, synaptic transmission or anatomical length / speed calibration.'],
        validation=['Resting equilibrium', 'Weak vs suprathreshold pulse', 'Propagation delay', 'Recovery suppression', 'Effective coupling comparison'],
        visualization=dict(scene='neuron', primary='normalized potential u', secondary='recovery v'),
        source='https://www.scholarpedia.org/article/FitzHugh-Nagumo_model'),
}

def experiment(experiment_id: str) -> dict:
    schema = PARAMETERS[experiment_id]
    return dict(id=experiment_id, **METADATA[experiment_id], parameters=schema.model_json_schema(), defaults=schema().model_dump())
