import {useEffect,useMemo} from 'react';
import * as THREE from 'three';

export function SceneLabel({ position, text, kind = 'primary' }: { position: [number, number, number]; text: string; kind?: 'primary' | 'secondary' | 'graduation' | 'bottle' }) {
  // Native sprites share the R3F lifecycle; no separate DOM/React roots to unmount.
  const texture = useMemo(() => {
    const canvas = document.createElement('canvas');
    const context = canvas.getContext('2d')!;
    const font = '500 24px system-ui, sans-serif';
    context.font = font;
    canvas.width = Math.ceil(context.measureText(text).width) + 28;
    canvas.height = 46;
    context.font = font;
    if (kind !== 'graduation') {
      context.fillStyle = kind === 'bottle' ? '#eceddf' : '#17253be6';
      context.beginPath(); context.roundRect(0, 0, canvas.width, canvas.height, 7); context.fill();
    }
    context.fillStyle = kind === 'bottle' ? '#3b4c3a' : kind === 'secondary' ? '#b5c9d4' : '#d6e5ee';
    context.textAlign = 'center'; context.textBaseline = 'middle';
    context.fillText(text, canvas.width / 2, canvas.height / 2);
    const map = new THREE.CanvasTexture(canvas); map.colorSpace = THREE.SRGBColorSpace;
    return map;
  }, [text, kind]);
  useEffect(() => () => texture.dispose(), [texture]);
  const height = kind === 'graduation' ? .13 : kind === 'bottle' ? .21 : kind === 'secondary' ? .21 : .25;
  return <sprite position={position} scale={[texture.image.width / texture.image.height * height, height, 1]} renderOrder={10}><spriteMaterial map={texture} transparent depthTest={false} depthWrite={false} toneMapped={false} /></sprite>;
}
