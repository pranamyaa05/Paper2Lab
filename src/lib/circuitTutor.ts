import { createCircuitComponent, CIRCUIT_COMPONENTS, isReplaceableComponent, type CircuitComponentType, type CircuitParameters } from "./sim/circuitGraph";
import { circuitPartName, COMPONENT_NAMES, type UploadedCircuit } from "./sim/uploadedCircuit";

export interface ReplaceComponentAction {
  type: "replace_component";
  target_id: string;
  new_component_type: CircuitComponentType;
  parameters: Partial<CircuitParameters[CircuitComponentType]>;
  asset_variant?: "wirewound_rheostat";
}

const TYPES: Record<string, CircuitComponentType> = {
  resistor: "resistor", bulb: "bulb", lamp: "bulb", "light bulb": "bulb",
  inductor: "inductor", coil: "inductor", capacitor: "capacitor", condenser: "capacitor",
  "voltage source": "voltage_source", "ac voltage source": "voltage_source", "dc voltage source": "voltage_source",
  battery: "voltage_source", switch: "switch",
};
const COMMAND = /^(?:(?:please|(?:can|could|would) you)\s+)?(?:replace|change|swap)\s+(.+?)\s+(?:with|back to|for|to|into)\s+(.+?)\s*[.!?]?$/i;

/** Validate both local and AI proposals with the same whitelist and SI parameter rules. */
export function validateReplacement(value: unknown, circuit: UploadedCircuit | undefined): ReplaceComponentAction {
  if (!circuit) throw new Error("This diagram has no supported circuit graph for component replacement.");
  if (!value || typeof value !== "object") throw new Error("The replacement command is invalid.");
  const action = value as Record<string, unknown>;
  if (action.type !== "replace_component" || Object.keys(action).some(key => !["type", "target_id", "new_component_type", "parameters", "asset_variant"].includes(key))) {
    throw new Error("The replacement command contains unsupported fields.");
  }
  const target = circuit.graph.components.find(part => part.id === action.target_id);
  if (typeof action.target_id !== "string" || !target) {
    throw new Error("The target ID does not belong to this circuit.");
  }
  if (typeof action.new_component_type !== "string" || !Object.hasOwn(CIRCUIT_COMPONENTS, action.new_component_type)) {
    throw new Error("That component type is not supported by the circuit solver.");
  }
  const parameters = action.parameters ?? {};
  if (typeof parameters !== "object" || Array.isArray(parameters)) throw new Error("Replacement parameters must be SI values.");
  const type = action.new_component_type as CircuitComponentType;
  if (action.asset_variant !== undefined && (action.asset_variant !== "wirewound_rheostat" || type !== "resistor")) {
    throw new Error("That geometry is incompatible with the requested electrical component.");
  }
  if (!isReplaceableComponent(target.type) || !isReplaceableComponent(type)) throw new Error("Measuring instruments stay connected to their original terminals.");
  const typed = parameters as ReplaceComponentAction["parameters"];
  createCircuitComponent(action.target_id, type, typed);
  return { type: "replace_component", target_id: action.target_id, new_component_type: type, parameters: typed,
    ...(action.asset_variant === "wirewound_rheostat" && { asset_variant: action.asset_variant }) };
}

export function circuitCommand(question: string, circuit?: UploadedCircuit): ReplaceComponentAction | string | null {
  const text = question.trim();
  const match = COMMAND.exec(text);
  if (!match) {
    if (/^(?:please\s+)?(?:replace|swap)\b/i.test(text)) return 'Specify one part and its replacement, for example "Replace L1 with a capacitor."';
    if (/^(?:please\s+)?(?:connect|disconnect|add|remove)\s+(?:a |an |the )?(?:resistor|inductor|capacitor|voltage source|switch|wire)\b/i.test(text)) {
      return "Circuit rewiring, adding and removing parts are not available. You can replace a part while keeping its two connections.";
    }
    return null;
  }
  const source = match[1]!.toLowerCase().replace(/^(?:the|a|an)\s+/, "").trim();
  const namedType = Object.hasOwn(TYPES, source) ? TYPES[source] : undefined;
  const destination = match[2]!.toLowerCase().replace(/^(?:the|a|an)\s+/, "").trim();
  const componentRequest = /^(?:replace|swap)\b/i.test(text.replace(/^(?:please|(?:can|could|would) you)\s+/i, ""));
  if (!componentRequest && !namedType && !Object.hasOwn(TYPES, destination) &&
      !circuit?.graph.components.some(part => part.id.toLowerCase() === source)) return null;
  if (!circuit) return "This diagram has no supported circuit graph for component replacement.";
  const idMatches = circuit.graph.components.filter(part => part.id.toLowerCase() === source);
  const candidates = idMatches.length ? idMatches : circuit.graph.components.filter(part => namedType
    ? part.type === namedType : circuitPartName(part).toLowerCase() === source);
  if (candidates.length > 1) return `More than one part matches. Specify its ID: ${candidates.map(part => part.id).join(", ")}.`;
  const target = candidates[0];
  if (!target) return `I couldn't find a circuit component called "${source}". Use a part ID from the circuit panel.`;
  if (/^(?:wirewound )?rheostat$/.test(destination)) return {
    type: "replace_component", target_id: target.id, new_component_type: "resistor",
    parameters: target.type === "resistor" ? { resistanceOhms: target.parameters.resistanceOhms } : {},
    asset_variant: "wirewound_rheostat",
  };
  const type = Object.hasOwn(TYPES, destination) ? TYPES[destination] : undefined;
  if (!type) return `"${destination}" is not a supported replacement. Choose ${Object.values(COMPONENT_NAMES).join(", ")}.`;
  return { type: "replace_component", target_id: target.id, new_component_type: type, parameters: {} };
}
