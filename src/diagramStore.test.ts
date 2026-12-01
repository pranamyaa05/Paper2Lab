import {expect,it} from 'vitest';
import {approvedAssetUrl} from './diagramStore';
it.each(['https://evil.example/model.glb','//evil.example/model.glb','/models/../secret.glb','/api/diagram-lab/assets/not-a-hash.glb','javascript:alert(1)'])('rejects unapproved model references: %s',url=>{expect(approvedAssetUrl(url)).toBe(false);});
it('permits existing local assets and content-addressed model cache references',()=>{
 expect(approvedAssetUrl('/models/neuron.glb')).toBe(true);
 expect(approvedAssetUrl(`/api/diagram-lab/assets/${'a'.repeat(64)}.glb`)).toBe(true);
});
