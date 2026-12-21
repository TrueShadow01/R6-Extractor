import * as THREE from "three";

export function installStudioEnvironment(renderer, scene) {
    const studio = new THREE.Scene();
    studio.background = new THREE.Color().setRGB(0.08, 0.08, 0.08);

    const geometry = new THREE.PlaneGeometry(1, 1);
    const materials = [];

    function panel(position, size, brightness) {
        const material = new THREE.MeshBasicMaterial({ color: new THREE.Color().setRGB(brightness, brightness, brightness), side: THREE.DoubleSide, toneMapped: false });
        materials.push(material)

        const mesh = new THREE.Mesh(geometry, material);
        mesh.position.set(...position);
        mesh.scale.set(size[0], size[1], 1);
        mesh.lookAt(0, 0, 0);
        studio.add(mesh);
    }

    // These panels provide reflections in the studio environment map
    panel([-4, 3, 4], [3, 5], 5);
    panel([4, 1, 2], [2, 4], 3);
    panel([0, 5, -1], [4, 3], 4);
    panel([0, 1, -5], [3, 3], 2);

    const generator = new THREE.PMREMGenerator(renderer);
    let environment;

    try {
        environment = generator.fromScene(studio, 0.04, 0.1, 50);
    } finally {
        geometry.dispose();
        for (const material of materials) {
            material.dispose();
        }

        generator.dispose();
    }

    scene.environment = environment.texture;
    scene.environmentIntensity = 0.6;

    return () => {
        if (scene.environment == environment.texture) {
            scene.environment = null;
        }
        environment.dispose();
    };
}

export function makeContactShadow(renderer, scene, bounds, operator) {
    // bake a soft footprint from the lowest part of this static model
    const center = bounds.getCenter(new THREE.Vector3());
    const size = bounds.getSize(new THREE.Vector3());

    const width = Math.max(size.x, size.z, size.y * 0.45) * 1.65;
    const half = width / 2;

    const depth = Math.max(size.y * (operator ? 0.12 : 0.06), width * 0.015);
    const top = new THREE.OrthographicCamera(-half, half, half, -half, 0, depth * 1.1);

    top.up.set(0, 0, -1);
    top.position.set(center.x, bounds.min.y + depth, center.z);
    top.lookAt(center.x, bounds.min.y, center.z);

    const mask = document.createElement("canvas");
    mask.width = mask.height = 256;

    const source = mask.cloneNode();
    const raw = source.getContext("2d");
    const ctx = mask.getContext("2d");

    if (!ctx || !raw) {
        return null;
    }

    const white = new THREE.MeshBasicMaterial({
        side: THREE.DoubleSide,
        toneMapped: false
    });
    
    const target = new THREE.WebGLRenderTarget(256, 256);

    const previousTarget = renderer.getRenderTarget();
    const previous = scene.overrideMaterial;

    const clear = renderer.getClearColor(new THREE.Color());
    const alpha = renderer.getClearAlpha();

    try {
        scene.overrideMaterial = white;

        renderer.setRenderTarget(target);
        renderer.setClearColor(0x000000, 1);
        renderer.render(scene, top);

        const pixels = raw.createImageData(256, 256);

        renderer.readRenderTargetPixels(target, 0, 0, 256, 256, new Uint8Array(pixels.data.buffer));

        raw.putImageData(pixels, 0, 0);
        ctx.fillRect(0, 0, 256, 256);

        for (const [blur, opacity] of [[16, 0.85], [2, 0.48]]) {
            ctx.filter = `blur(${blur}px)`;
            ctx.globalAlpha = opacity;
            ctx.globalCompositeOperation = "lighter";
            ctx.drawImage(source, 0, 0);
        }
    } finally {
        scene.overrideMaterial = previous;
        renderer.setRenderTarget(previousTarget);
        renderer.setClearColor(clear, alpha);

        target.dispose();
        white.dispose();
    }

    const texture = new THREE.CanvasTexture(mask);
    texture.flipY = false;

    const shadow = new THREE.Mesh(
        new THREE.PlaneGeometry(width, width),
        new THREE.MeshBasicMaterial({
            alphaMap: texture,
            color: 0x171412,
            transparent: true,
            opacity: operator ? 0.65 : 0.28,
            depthWrite: false,
            toneMapped: false
        })
    );

    shadow.rotation.x = -Math.PI / 2;

    shadow.position.set(center.x, bounds.min.y - width * 0.001, center.z);

    shadow.renderOrder = -1;
    scene.add(shadow);

    window.addEventListener("pagehide", () => {
        texture.dispose();
        shadow.material.dispose();
        shadow.geometry.dispose();
    }, { once: true });

    return shadow;
}