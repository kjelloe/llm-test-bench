import * as THREE from 'three';

// Returns the model: +Y up, its front facing +Z, centred on the origin, built from Three.js geometry and materials in code.
export function createModel(): THREE.Object3D {
  const root = new THREE.Group();
  return root;
}
