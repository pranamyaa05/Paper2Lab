/** Provider-independent tutor output. No ElevenLabs request is made by this interface. */
export interface TutorAction {type:'highlight'|'focus';componentId:string;}
export interface VoiceExplanation {text:string;selectedComponentId:string|null;actions:TutorAction[];languageCode:string;provider:'local'|'existing-tutor';}
export interface VoiceService {speak(explanation:VoiceExplanation,signal?:AbortSignal):Promise<void>;stop():void;}
export function componentExplanation(text:string,id:string|null,languageCode='en'):VoiceExplanation {
 return {text,selectedComponentId:id,actions:id?[{type:'highlight',componentId:id},{type:'focus',componentId:id}]:[],languageCode,provider:'local'};
}
