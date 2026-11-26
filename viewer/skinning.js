import * as THREE from "three";

export function installEightWeightPreview(loader) {
    loader.register(parser => {
        const weights = new Map();

        return {
            name: "R6_eight_weight_preview",

            async beforeRoot() {
                const needed = new Set();

                for (const mesh of parser.json.meshes ?? []) {
                    for (const primitive of mesh.primitives) {
                        const a = primitive.attributes;

                        if (a.JOINTS_1 === undefined && a.WEIGHTS_1 === undefined) {
                            continue;
                        }

                        if ([a.JOINTS_0, a.WEIGHTS_0, a.JOINTS_1, a.WEIGHTS_1].some(value => value === undefined)) {
                            throw new Error("Incomplete eight-weight skin");
                        }

                        needed.add(a.WEIGHTS_0);
                    }
                }

                // Сохраните эти значения до того, как GLTFLoader нормализует первые четыре
                for (const index of needed) {
                    const attribute = await parser.getDependency("accessor", index);
                    weights.set(index, attribute.clone());
                }
            },

            afterRoot(gltf) {
                if (!weights.size) {
                    return;
                }

                if (gltf.animations.length) {
                    throw new Error("Eight-weight preview currently requires a static model");
                }

                for (const scene of gltf.scenes) {
                    scene.updateMatrixWorld(true);
                    const meshes = [];

                    scene.traverse(mesh => {
                        if (mesh.isSkinnedMesh && mesh.geometry.hasAttribute("weights_1")) {
                            meshes.push(mesh);
                        }
                    });

                    for (const mesh of meshes) {
                        const association = parser.associations.get(mesh);
                        const primitive = parser.json.meshes[association.meshes].primitives[association.primitives];
                        const original = weights.get(primitive.attributes.WEIGHTS_0);
                        const geometry = mesh.geometry.clone();

                        if (Object.keys(geometry.morphAttributes).length) {
                            throw new Error("Eight-weight preview does not support morph targets");
                        }

                        const attributes = [
                            [geometry.getAttribute("skinIndex"), original],
                            [
                                geometry.getAttribute("joints_1"),
                                geometry.getAttribute("weights_1")
                            ],
                        ];
                        const positions = geometry.getAttribute("position");
                        const normals = geometry.getAttribute("normal");
                        const tangents = geometry.getAttribute("tangent");

                        for (const pair of attributes) {
                            for (const attribute of pair) {
                                if (!attribute || attribute.itemSize !== 4 || attribute.count !== positions.count) {
                                    throw new Error("Invalid eight-weight attribute layout");
                                }
                            }
                        }

                        const matrices = mesh.skeleton.bones.map((bone, index) =>
                            new THREE.Matrix4().multiplyMatrices(mesh.bindMatrixInverse, bone.matrixWorld).multiply(mesh.skeleton.boneInverses[index]).multiply(mesh.bindMatrix)
                        );
                        const skin = new THREE.Matrix4();
                        const direction = new THREE.Matrix3();
                        const vector = new THREE.Vector3();

                        for (let vertex = 0; vertex < positions.count; vertex++) {
                            skin.elements.fill(0);
                            let total = 0;

                            for (const [indices, values] of attributes) {
                                for (let influence = 0; influence < 4; influence++) {
                                    const weight = values.getComponent(vertex, influence);

                                    if (!Number.isFinite(weight) || weight < 0) {
                                        throw new Error("Invalid skin weight");
                                    }

                                    if (weight === 0) {
                                        continue;
                                    }

                                    const joint = indices.getComponent(vertex, influence);
                                    if (!Number.isInteger(joint) || !matrices[joint]) {
                                        throw new Error("Invalid skin joint");
                                    }

                                    total += weight;
                                    for (let k = 0; k < 16; k++) {
                                        skin.elements[k] += matrices[joint].elements[k] * weight;
                                    }
                                }
                            }

                            if (Math.abs(total - 1) > 0.0001) {
                                throw new Error("Eight skin weights must sum to 1");
                            }

                            for (let k = 0; k < 16; k++) {
                                skin.elements[k] /= total;
                            }

                            vector.fromBufferAttribute(positions, vertex).applyMatrix4(skin);
                            positions.setXYZ(vertex, vector.x, vector.y, vector.z);

                            direction.setFromMatrix4(skin);
                            for (const attribute of [normals, tangents]) {
                                if (!attribute) {
                                    continue;
                                }

                                vector.fromBufferAttribute(attribute, vertex).applyMatrix3(direction).normalize();
                                attribute.setXYZ(vertex, vector.x, vector.y, vector.z);
                            }
                        }

                        for (const name of ["skinIndex", "skinWeight", "joints_1", "weights_1"]) {
                            geometry.deleteAttribute(name);
                        }

                        geometry.computeBoundingBox();
                        geometry.computeBoundingSphere();

                        const baked = new THREE.Mesh().copy(mesh, false);
                        baked.geometry = geometry;
                        for (const child of [...mesh.children]) {
                            baked.add(child);
                        }

                        mesh.parent.add(baked);
                        mesh.removeFromParent();
                        parser.associations.set(baked, association);
                        parser.associations.delete(mesh);
                    }
                }
            },
        };
    });
}
