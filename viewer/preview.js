import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { installEightWeightPreview } from "./skinning.js";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { applySiegeMaterials } from "./materials.js";
import { applySiegeClothing } from "./clothing.js";
import { applySiegeGlass } from "./glass.js";
import { applySiegeSurfaces } from "./surface.js";
import { applyExperimentalHair } from "./hair.js";
import { installStudioEnvironment, makeContactShadow } from "./environment.js";
import { installPreviewReload } from "./reload.js";
import { installMaterialInspector } from "./inspector.js";

const status = document.querySelector("#status");

const renderer = new THREE.WebGLRenderer({ antialias: true })
renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
renderer.outputColorSpace = THREE.SRGBColorSpace;
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.setClearColor(0x24282d);
document.body.appendChild(renderer.domElement);

const scene = new THREE.Scene();
const disposeEnvironment = installStudioEnvironment(renderer, scene);
window.addEventListener("pagehide", disposeEnvironment, { once: true });
const camera = new THREE.PerspectiveCamera(40, 1, 0.01, 1000);
camera.position.set(2, 1.5, 3);

const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = true;

scene.add(new THREE.HemisphereLight(0xffffff, 0x505060, 2));
const key = new THREE.DirectionalLight(0xffffff, 3);
key.position.set(3, 5, 4);
scene.add(key);

const fill = new THREE.DirectionalLight(0xffffff, 1);
fill.position.set(-3, 2, -4);
scene.add(fill);

const model = new THREE.Group();
scene.add(model);

function resize() {
    const width = Math.max(innerWidth, 1);
    const height = Math.max(innerHeight, 1);
    renderer.setSize(width, height);
    camera.aspect = width / height;
    camera.updateProjectionMatrix();
}

let frontView = false;
let studioBounds = null;

function frameModel(view = "fit") {
    if (!studioBounds) {
        model.updateWorldMatrix(true);
    }

    const bounds = studioBounds ?? new THREE.Box3().setFromObject(model);

    if (bounds.isEmpty()) {
        return;
    }

    const sphere = bounds.getBoundingSphere(new THREE.Sphere());
    const radius = Math.max(sphere.radius, 0.01);

    const vertical = THREE.MathUtils.degToRad(camera.fov / 2);
    const horizontal = Math.atan(Math.tan(vertical) * camera.aspect);

    const sign = frontView ? -1 : 1;
    const direction = new THREE.Vector3(0.2, 0.08, sign);

    if (view === "front" || view === "portrait") {
        direction.set(0, 0, sign);
    }

    if (view === "back") {
        direction.set(0, 0, -sign);
    }
    if (view === "side") {
        direction.set(1, 0, 0);
    }
    if (view === "top") {
        direction.set(0, 1, sign * 0.0001);
    }

    direction.normalize();

    let distance = radius / Math.sin(Math.min(vertical, horizontal)) * 1.15;

    if (studioBounds) {
        controls.enableDamping = false;
        controls.update();
        controls.enableDamping = true;

        // fit the projected box, keeping the top toolbar clear
        const center = sphere.center;

        const rotation = new THREE.Matrix4().lookAt(direction, new THREE.Vector3(), camera.up);

        const box = bounds.clone().translate(center.clone().negate());

        const half = box.applyMatrix4(rotation.transpose()).max;

        const fraction = THREE.MathUtils.clamp(1 - 120 / innerHeight, 0.4, 0.83);

        distance = half.z + Math.max(half.x / Math.tan(horizontal) / 0.88, half.y / Math.tan(vertical) / fraction);

        if (view === "portrait") {
            const height = bounds.max.y - bounds.min.y;

            center.y = bounds.max.y - height * 0.14;

            distance = height * 0.19 / Math.tan(Math.min(vertical, horizontal));
        }
    }

    controls.target.copy(sphere.center);

    camera.position.copy(sphere.center).addScaledVector(direction, distance);

    camera.near = Math.max(radius / 1000, 0.0001);
    camera.far = distance + radius * 100;

    camera.updateProjectionMatrix();
    controls.update();
}

function setupStudio() {
    model.updateWorldMatrix(true, true);

    studioBounds = new THREE.Box3().setFromObject(model, true);

    if (studioBounds.isEmpty()) {
        return;
    }

    camera.fov = 32;

    let shadow;

    try {
        shadow = makeContactShadow(renderer, scene, studioBounds, frontView);
    } catch (error) {
        console.warn("Contact shadow unavailable", error);
    }

    const studio = document.querySelector("#studio");
    const views = document.querySelector("#views");

    if (frontView) {
        views.add(new Option("Portrait", "portrait"));
    }

    studio.hidden = views.hidden = false;

    function setStudio(on) {
        studio.setAttribute("aria-pressed", String(on));

        if (shadow) {
            shadow.visible = on;
        }

        const z = on && frontView ? -4 : 4;

        key.position.set(3, 5, z);
        key.intensity = on ? 2.4 : 3;

        fill.position.set(-3, 2, -z);
        fill.intensity = on ? 1.5 : 1;
    }

    setStudio(true);

    studio.onclick = () => {
        setStudio(studio.getAttribute("aria-pressed") !== "true");
    };

    views.onchange = () => {
        if (views.value) {
            frameModel(views.value);
        }

        views.value = "";
        views.blur();
    };

    window.addEventListener("keydown", event => {
        if (event.ctrlKey || event.altKey || event.metaKey || event.target === views) {
            return;
        }

        if (event.key.toLowerCase() === "f") {
            frameModel();
        }
    });
}

window.addEventListener("resize", resize);
document.querySelector("#frame").onclick = () => frameModel();
resize();

renderer.setAnimationLoop(() => {
    controls.update();
    renderer.render(scene, camera);
});

window.r6Audit.capture = function(view) {
    if (!window.r6Audit.ready) {
        throw new Error("Preview is not ready");
    }
    if (!["front", "back", "head"].includes(view)) {
        throw new Error("Unknown view");
    }
    if (renderer.getContext().isContextLost()) {
        throw new Error("WebGL context lost");
    }

    model.updateWorldMatrix(true, true);
    const bounds = new THREE.Box3().setFromObject(model);
    if (bounds.isEmpty()) {
        throw new Error("Empty model bounds");
    }

    const size = bounds.getSize(new THREE.Vector3());

    // Approximate head framing. Full Preview remains the visual reference
    if (view === "head") {
        const center = bounds.getCenter(new THREE.Vector3());
        const height = size.y * 0.28;
        bounds.min.set(
            center.x - height * 0.6,
            bounds.max.y - height,
            center.z - height * 0.5
        );
        bounds.max.x = center.x + height * 0.6;
        bounds.max.z = center.z + height * 0.5;
    }

    const sphere = bounds.getBoundingSphere(new THREE.Sphere());
    const shot = new THREE.PerspectiveCamera(40, 640 / 800, 0.001, 1000);
    const angle = Math.atan(Math.tan(THREE.MathUtils.degToRad(20)) * shot.aspect);
    const distance = Math.max(sphere.radius, 0.01) / Math.sin(angle) * 1.08;

    shot.position.copy(sphere.center).add(new THREE.Vector3(0, 0, view === "back" ? distance : -distance));
    shot.lookAt(sphere.center);
    shot.far = distance + sphere.radius * 100;
    shot.updateProjectionMatrix();

    const oldSize = renderer.getSize(new THREE.Vector2());
    const oldRatio = renderer.getPixelRatio();

    try {
        renderer.setPixelRatio(1);
        renderer.setSize(640, 800, false);
        renderer.render(scene, shot);

        if (renderer.getContext().isContextLost()) {
            throw new Error("WebGL context lost");
        }

        return renderer.domElement.toDataURL("image/png");
    }
    finally {
        renderer.setPixelRatio(oldRatio);
        renderer.setSize(oldSize.x, oldSize.y, false);
        renderer.render(scene, camera);
    }
};

try {
    const response = await fetch("../manifest.json", { cache: "no-store" });
    if (!response.ok) {
        throw new Error(`Manifest request failed: ${response.status}`);
    }
    const manifest = await response.json();

    if (manifest.focus) {
        renderer.setClearColor(0xbfbdba);
        document.body.classList.add("focus");

        frontView = manifest.models.some(url => url.includes("/body/"));
    }

    const loader = new GLTFLoader();

    installEightWeightPreview(loader);

    for (const [index, url] of manifest.models.entries()) {
        if (window.r6Audit.error) {
            throw new Error(window.r6Audit.error);
        }

        status.querySelector("p").textContent = `${manifest.name} - Part ${index + 1} of ${manifest.models.length}`;
        const gltf = await loader.loadAsync(url);
        applySiegeMaterials(gltf);
        await applySiegeClothing(gltf, url, renderer.capabilities.getMaxAnisotropy());
        applySiegeGlass(gltf, url);
        await applySiegeSurfaces(gltf, url);
        const multisampled = renderer.getContext().getContextAttributes()?.antialias === true;
        await applyExperimentalHair(gltf, url, multisampled, renderer.capabilities.getMaxAnisotropy());

        // manual appearance correction for Fuze's default body only
        const source = gltf.parser.json;
        if (source.scenes?.[source.scene ?? 0]?.name === "000000156B7353F8") {
            gltf.scene.traverse(object => {
                if (object.isMesh && object.name === "part_00000007B8293A4C") {
                    object.visible = false;
                }
            });
        }

        model.add(gltf.scene);
    }

    if (manifest.focus) {
        setupStudio();
    }

    frameModel();
    installPreviewReload(camera, controls, manifest.models);

    installMaterialInspector(renderer, camera, model);
    if (window.r6Audit.error) {
        throw new Error(window.r6Audit.error);
    }

    window.r6Audit.ready = true;
    delete status.dataset.state;
    status.textContent = `${manifest.name} · Left Click drag: orbit · Right Click drag: pan · Mouse Wheel: zoom`;
    if (manifest.focus) {
        status.textContent = manifest.name;
    }
} catch (error) {
    if (!window.r6Audit.error) {
        window.r6Audit.fail(error);
    }
    console.error(error);
}