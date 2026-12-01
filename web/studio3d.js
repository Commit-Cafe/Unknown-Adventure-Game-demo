/**
 * 《未知探险》Three.js 3D 演播室引擎
 * Pass 2：精细精修（Refinement）
 * - 浅色高端脑综实景演播厅（弧形木栅幕墙、环形吊灯、大理石纹理圆桌+香槟金镶边）
 * - 8 套人设差异化 3D 角色立像（专属实体配饰 + 情感词动态面部贴图 + 呼吸/发言前倾/出局后退）
 * - 桌前高清 3D 铭牌、可翻转实体行动牌、中央大号 3D 任务事件牌、5 颗发光能量血柱
 * - 3D 空中发光战术弧线（攻击/强杀/暗查/投票）+ 6 号翡翠护盾穹顶 + 电影感导演运镜
 */
import * as THREE from "three";
import { OrbitControls } from "three/addons/OrbitControls.js";

const SOFT_HEX = {
  glasses_prism: 0x5c8ab5,
  wolf_visor: 0xb85d5d,
  fox_mask: 0xc98d4b,
  compass_helm: 0x4f947a,
  eye_monocle: 0x826ca8,
  dice_crown: 0xba6575,
  shield_crest: 0x4b8f8e,
  mic_spark: 0xb89c46,
};

const CARD_STYLE = {
  1: { title: "1号·暗查", bg: "#eff6ff", border: "#1d4ed8", text: "#1e40af" },
  2: { title: "2号·险抽", bg: "#fffbeb", border: "#b45309", text: "#92400e" },
  3: { title: "3号·邻击", bg: "#fff7ed", border: "#c2410c", text: "#9a3412" },
  4: { title: "4号·权票", bg: "#fefce8", border: "#a16207", text: "#854d0e" },
  5: { title: "5号·强杀", bg: "#fef2f2", border: "#c81e1e", text: "#991b1b" },
  6: { title: "6号·防护", bg: "#ecfdf5", border: "#047857", text: "#065f46" },
};

const EVENT_STYLE = {
  safe: { title: "安全任务", sub: "全员无损 · 2号摸2牌", bg: "#ecfdf5", border: "#047857", text: "#047857", ring: 0x10b981 },
  mild: { title: "轻度突发事件", sub: "全员 -1（公示后 -2）", bg: "#fffbeb", border: "#b45309", text: "#b45309", ring: 0xd97706 },
  moderate: { title: "中度突发事件", sub: "出牌 -1 / 未出 -2", bg: "#fff7ed", border: "#c2410c", text: "#c2410c", ring: 0xea580c },
  severe: { title: "重度突发事件", sub: "全员 -2 体力", bg: "#fef2f2", border: "#c81e1e", text: "#c81e1e", ring: 0xdc2626 },
  unknown: { title: "未知任务", sub: "暗置博弈中", bg: "#f8fafc", border: "#64748b", text: "#334155", ring: 0x94a3b8 },
};

// ----------------------------------------------------------------------
// 程序化高清 Canvas 纹理工具（零外部贴图依赖）
// ----------------------------------------------------------------------
function createMarbleTableTexture() {
  const c = document.createElement("canvas");
  c.width = 512;
  c.height = 512;
  const ctx = c.getContext("2d");
  const grad = ctx.createRadialGradient(256, 256, 30, 256, 256, 256);
  grad.addColorStop(0, "#faf8f4");
  grad.addColorStop(0.72, "#f1eee7");
  grad.addColorStop(1, "#e7e2d8");
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, 512, 512);

  // 极淡柔和石纹
  ctx.strokeStyle = "rgba(180, 172, 158, 0.16)";
  for (let i = 0; i < 18; i++) {
    ctx.lineWidth = 1 + (i % 3);
    ctx.beginPath();
    ctx.moveTo((i * 47) % 512, 0);
    ctx.bezierCurveTo(
      (i * 93) % 512, 170,
      (i * 137) % 512, 340,
      ((i * 71) + 120) % 512, 512
    );
    ctx.stroke();
  }
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

function createFaceTexture(emotion, alive, accentHex) {
  const c = document.createElement("canvas");
  c.width = 256;
  c.height = 256;
  const ctx = c.getContext("2d");
  ctx.fillStyle = alive ? "#fdfbf7" : "#d1d5db";
  ctx.fillRect(0, 0, 256, 256);

  const ink = alive ? "#1f2937" : "#64748b";
  const accent = "#" + accentHex.toString(16).padStart(6, "0");
  const e = String(emotion || "");
  let mood = "calm";
  if (!alive) mood = "dead";
  else if (/笑|窃喜|兴致|挑眉|玩味|胜券|温和|得意/.test(e)) mood = "smirk";
  else if (/警觉|冷|质问|逼|杀|戒备|皱眉|凝重|拍桌|反驳|施压|吐槽/.test(e)) mood = "intense";
  else if (/恍然|惊|震|反应/.test(e)) mood = "shock";

  ctx.strokeStyle = ink;
  ctx.fillStyle = ink;
  ctx.lineCap = "round";

  // 脸颊微红（活人感）
  if (alive) {
    ctx.fillStyle = "rgba(244, 114, 114, 0.12)";
    ctx.beginPath();
    ctx.arc(82, 146, 16, 0, Math.PI * 2);
    ctx.arc(174, 146, 16, 0, Math.PI * 2);
    ctx.fill();
  }

  ctx.fillStyle = ink;
  if (mood === "dead") {
    ctx.lineWidth = 7;
    for (const cx of [96, 160]) {
      ctx.beginPath();
      ctx.moveTo(cx - 12, 110); ctx.lineTo(cx + 12, 134);
      ctx.moveTo(cx + 12, 110); ctx.lineTo(cx - 12, 134);
      ctx.stroke();
    }
    ctx.beginPath();
    ctx.moveTo(106, 168);
    ctx.quadraticCurveTo(128, 155, 150, 168);
    ctx.stroke();
  } else if (mood === "smirk") {
    ctx.lineWidth = 6;
    ctx.beginPath();
    ctx.moveTo(82, 122); ctx.quadraticCurveTo(96, 108, 110, 122);
    ctx.moveTo(146, 122); ctx.quadraticCurveTo(160, 108, 174, 122);
    ctx.stroke();
    ctx.strokeStyle = accent;
    ctx.beginPath();
    ctx.moveTo(80, 96); ctx.quadraticCurveTo(96, 90, 112, 96);
    ctx.moveTo(144, 92); ctx.quadraticCurveTo(160, 84, 178, 96);
    ctx.stroke();
    ctx.strokeStyle = ink;
    ctx.beginPath();
    ctx.moveTo(102, 162); ctx.quadraticCurveTo(132, 178, 156, 154);
    ctx.stroke();
  } else if (mood === "intense") {
    ctx.fillRect(82, 114, 28, 11);
    ctx.fillRect(146, 114, 28, 11);
    ctx.lineWidth = 7;
    ctx.strokeStyle = accent;
    ctx.beginPath();
    ctx.moveTo(78, 92); ctx.lineTo(116, 106);
    ctx.moveTo(178, 92); ctx.lineTo(140, 106);
    ctx.stroke();
    ctx.strokeStyle = ink;
    ctx.beginPath();
    ctx.moveTo(108, 166); ctx.lineTo(148, 162);
    ctx.stroke();
  } else if (mood === "shock") {
    ctx.lineWidth = 6;
    ctx.beginPath();
    ctx.arc(96, 120, 12, 0, Math.PI * 2);
    ctx.arc(160, 120, 12, 0, Math.PI * 2);
    ctx.stroke();
    ctx.beginPath();
    ctx.arc(128, 166, 11, 0, Math.PI * 2);
    ctx.stroke();
  } else {
    ctx.beginPath();
    ctx.arc(96, 120, 8.5, 0, Math.PI * 2);
    ctx.arc(160, 120, 8.5, 0, Math.PI * 2);
    ctx.fill();
    ctx.lineWidth = 6;
    ctx.strokeStyle = accent;
    ctx.beginPath();
    ctx.moveTo(80, 96); ctx.quadraticCurveTo(96, 91, 112, 96);
    ctx.moveTo(144, 96); ctx.quadraticCurveTo(160, 91, 176, 96);
    ctx.stroke();
    ctx.strokeStyle = ink;
    ctx.beginPath();
    ctx.moveTo(108, 162); ctx.quadraticCurveTo(128, 170, 148, 162);
    ctx.stroke();
  }

  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

function createPlaqueTexture(seat, codename, roleLabel, roleColor, alive) {
  const c = document.createElement("canvas");
  c.width = 320;
  c.height = 112;
  const ctx = c.getContext("2d");

  ctx.fillStyle = alive ? "#ffffff" : "#e5e7eb";
  ctx.fillRect(0, 0, 320, 112);

  // 左侧身份色条
  ctx.fillStyle = roleColor;
  ctx.fillRect(0, 0, 14, 112);

  ctx.strokeStyle = "#cbd5e1";
  ctx.lineWidth = 4;
  ctx.strokeRect(2, 2, 316, 108);

  ctx.fillStyle = alive ? "#141821" : "#64748b";
  ctx.font = "900 38px 'Microsoft YaHei', sans-serif";
  ctx.fillText(`${seat}号玩家`, 26, 52);

  ctx.fillStyle = "#525b6c";
  ctx.font = "600 22px 'Microsoft YaHei', sans-serif";
  ctx.fillText(codename || "", 26, 90);

  if (roleLabel) {
    ctx.fillStyle = roleColor;
    ctx.font = "800 21px 'Microsoft YaHei', sans-serif";
    ctx.textAlign = "right";
    ctx.fillText(roleLabel, 304, 48);
    ctx.textAlign = "left";
  }

  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

function createActionCardTexture(cardNum) {
  const c = document.createElement("canvas");
  c.width = 220;
  c.height = 300;
  const ctx = c.getContext("2d");

  if (!cardNum) {
    // 暗置牌背
    ctx.fillStyle = "#1e293b";
    ctx.fillRect(0, 0, 220, 300);
    ctx.strokeStyle = "#94a3b8";
    ctx.lineWidth = 8;
    ctx.strokeRect(12, 12, 196, 276);
    ctx.fillStyle = "#e2e8f0";
    ctx.font = "800 28px 'Microsoft YaHei', sans-serif";
    ctx.textAlign = "center";
    ctx.fillText("暗置", 110, 140);
    ctx.font = "600 20px 'Microsoft YaHei', sans-serif";
    ctx.fillStyle = "#94a3b8";
    ctx.fillText("行动牌", 110, 178);
  } else {
    const st = CARD_STYLE[cardNum] || CARD_STYLE[1];
    ctx.fillStyle = st.bg;
    ctx.fillRect(0, 0, 220, 300);
    ctx.strokeStyle = st.border;
    ctx.lineWidth = 12;
    ctx.strokeRect(8, 8, 204, 284);
    ctx.fillStyle = st.text;
    ctx.textAlign = "center";
    ctx.font = "900 84px 'Microsoft YaHei', sans-serif";
    ctx.fillText(String(cardNum), 110, 145);
    ctx.font = "800 32px 'Microsoft YaHei', sans-serif";
    ctx.fillText(st.title.split("·")[1] || "", 110, 222);
  }
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

function createEventCardTexture(eventKey, roundNum, revealed) {
  const c = document.createElement("canvas");
  c.width = 420;
  c.height = 260;
  const ctx = c.getContext("2d");
  const st = EVENT_STYLE[eventKey] || EVENT_STYLE.unknown;

  ctx.fillStyle = st.bg;
  ctx.fillRect(0, 0, 420, 260);
  ctx.strokeStyle = st.border;
  ctx.lineWidth = 10;
  ctx.strokeRect(8, 8, 404, 244);

  ctx.textAlign = "center";
  ctx.fillStyle = "#64748b";
  ctx.font = "700 24px 'Microsoft YaHei', sans-serif";
  ctx.fillText(revealed ? `第 ${roundNum} 轮任务公布` : `第 ${roundNum} 轮任务`, 210, 56);

  ctx.fillStyle = st.text;
  ctx.font = "900 46px 'Microsoft YaHei', sans-serif";
  ctx.fillText(st.title, 210, 142);

  ctx.fillStyle = "#334155";
  ctx.font = "700 22px 'Microsoft YaHei', sans-serif";
  ctx.fillText(st.sub, 210, 205);

  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

function createHostPodiumTexture() {
  const c = document.createElement("canvas");
  c.width = 360;
  c.height = 160;
  const ctx = c.getContext("2d");
  ctx.fillStyle = "#263244";
  ctx.fillRect(0, 0, 360, 160);
  ctx.strokeStyle = "#cbd5e1";
  ctx.lineWidth = 5;
  ctx.strokeRect(8, 8, 344, 144);
  ctx.fillStyle = "#f8fafc";
  ctx.textAlign = "center";
  ctx.font = "900 34px 'Microsoft YaHei', sans-serif";
  ctx.fillText("未知探险", 180, 74);
  ctx.fillStyle = "#cbd5e1";
  ctx.font = "700 20px 'Microsoft YaHei', sans-serif";
  ctx.fillText("HOST · 现场主持台", 180, 118);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

export class UnknownAdventureStudio3D {
  constructor(container) {
    this.container = container;
    this.active = false;
    this.scene = null;
    this.camera = null;
    this.renderer = null;
    this.controls = null;
    this.rafId = null;
    this.clock = new THREE.Clock();
    this.elapsed = 0;

    this.seatGroups = new Map();
    this.centerCardMesh = null;
    this.centerRingMat = null;
    this.hostGroup = null;
    this.hostRing = null;
    this.linkGroup = null;
    this.linkPulses = [];

    this.camTargetPos = new THREE.Vector3(0, 7.1, 10.6);
    this.camTargetLook = new THREE.Vector3(0, 0.85, 0.1);
    this.userInteracting = false;

    this.lastState = null;
    this.lastView = "god";
    this.lastCamMode = "auto";
    this.lastBeat = null;
    this._eventTexKey = "";
    this._cardTexCache = new Map();
    this._inited = false;
  }

  init() {
    if (this._inited) return;
    this._inited = true;

    const w = this.container.clientWidth || 960;
    const h = this.container.clientHeight || 540;

    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color(0xf2f0ea);
    this.scene.fog = new THREE.Fog(0xf2f0ea, 20, 42);

    this.camera = new THREE.PerspectiveCamera(39, w / h, 0.1, 90);
    this.camera.position.copy(this.camTargetPos);

    this.renderer = new THREE.WebGLRenderer({
      antialias: true,
      powerPreference: "default",
      preserveDrawingBuffer: true,
    });
    this.renderer.setSize(w, h);
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.PCFShadowMap;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.04;
    this.renderer.domElement.addEventListener("webglcontextlost", (e) => {
      e.preventDefault();
      this._stopLoop();
    });
    this.container.appendChild(this.renderer.domElement);

    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.enableDamping = true;
    this.controls.dampingFactor = 0.08;
    this.controls.maxPolarAngle = Math.PI * 0.455;
    this.controls.minPolarAngle = 0.25;
    this.controls.minDistance = 5.4;
    this.controls.maxDistance = 18.5;
    this.controls.target.copy(this.camTargetLook);
    this.controls.addEventListener("start", () => {
      this.userInteracting = true;
    });

    this._setupLights();
    this._buildRefinedStudio();
    this._buildRefinedSeats();
    this._buildRefinedHost();

    this.linkGroup = new THREE.Group();
    this.scene.add(this.linkGroup);

    this._resizeObserver = new ResizeObserver(() => this.resize());
    this._resizeObserver.observe(this.container);
  }

  _setupLights() {
    const hemi = new THREE.HemisphereLight(0xffffff, 0xd9d2c5, 1.05);
    this.scene.add(hemi);

    const key = new THREE.DirectionalLight(0xfff9ee, 1.12);
    key.position.set(6.5, 13.5, 7.5);
    key.castShadow = true;
    key.shadow.mapSize.set(1024, 1024);
    key.shadow.camera.near = 2;
    key.shadow.camera.far = 32;
    key.shadow.camera.left = -9.5;
    key.shadow.camera.right = 9.5;
    key.shadow.camera.top = 9.5;
    key.shadow.camera.bottom = -9.5;
    key.shadow.bias = -0.0005;
    this.scene.add(key);

    const fill = new THREE.DirectionalLight(0xe0ecff, 0.55);
    fill.position.set(-7.5, 6.5, -8.5);
    this.scene.add(fill);

    // 圆桌正上方柔光点光源（模拟吊灯漫反射）
    const overhead = new THREE.PointLight(0xfff7e6, 0.55, 18, 1.6);
    overhead.position.set(0, 5.2, 0);
    this.scene.add(overhead);
  }

  _buildRefinedStudio() {
    // 1. 浅暖灰演播厅地板 + 双层微升舞台圆台 + 金属收边
    const floor = new THREE.Mesh(
      new THREE.CylinderGeometry(20, 20, 0.2, 64),
      new THREE.MeshStandardMaterial({ color: 0xeae7df, roughness: 0.9 })
    );
    floor.position.y = -0.1;
    floor.receiveShadow = true;
    this.scene.add(floor);

    const stagePad = new THREE.Mesh(
      new THREE.CylinderGeometry(7.2, 7.45, 0.14, 72),
      new THREE.MeshStandardMaterial({ color: 0xded9ce, roughness: 0.78 })
    );
    stagePad.position.y = 0.07;
    stagePad.receiveShadow = true;
    this.scene.add(stagePad);

    const stageTrim = new THREE.Mesh(
      new THREE.TorusGeometry(7.22, 0.035, 12, 96),
      new THREE.MeshStandardMaterial({ color: 0xc2ab7e, metalness: 0.65, roughness: 0.35 })
    );
    stageTrim.rotation.x = Math.PI / 2;
    stageTrim.position.y = 0.14;
    this.scene.add(stageTrim);

    // 2. 远景弧形演播室背景幕墙 + 竖向浅橡木栅格柱（营造实景综艺演播厅纵深感）
    const backdrop = new THREE.Mesh(
      new THREE.CylinderGeometry(12.2, 12.2, 6.5, 48, 1, true, Math.PI * 0.62, Math.PI * 0.76),
      new THREE.MeshStandardMaterial({ color: 0xe5e1d8, roughness: 0.88, side: THREE.BackSide })
    );
    backdrop.position.y = 3.2;
    this.scene.add(backdrop);

    const slatMat = new THREE.MeshStandardMaterial({ color: 0xcbbba0, roughness: 0.68 });
    for (let i = -9; i <= 9; i++) {
      const a = -Math.PI / 2 + i * 0.11;
      const slat = new THREE.Mesh(new THREE.BoxGeometry(0.14, 5.8, 0.16), slatMat);
      slat.position.set(Math.cos(a) * 11.75, 2.9, Math.sin(a) * 11.75);
      slat.lookAt(0, 2.9, 0);
      this.scene.add(slat);
    }

    // 3. 顶部悬浮环形柔光吊灯（不遮视线，倒影高级）
    const haloRing = new THREE.Mesh(
      new THREE.TorusGeometry(3.55, 0.065, 14, 72),
      new THREE.MeshStandardMaterial({
        color: 0xfffaf0,
        emissive: 0xfff3d6,
        emissiveIntensity: 0.7,
        roughness: 0.25,
      })
    );
    haloRing.rotation.x = Math.PI / 2;
    haloRing.position.y = 5.4;
    this.scene.add(haloRing);

    // 4. 精修大理石圆桌 + 凹槽香槟金镶边 + 圆柱底座
    const tableBase = new THREE.Mesh(
      new THREE.CylinderGeometry(1.55, 2.1, 0.72, 48),
      new THREE.MeshStandardMaterial({ color: 0xcbc4b6, roughness: 0.65 })
    );
    tableBase.position.y = 0.44;
    tableBase.castShadow = true;
    tableBase.receiveShadow = true;
    this.scene.add(tableBase);

    const tableTex = createMarbleTableTexture();
    const tableTop = new THREE.Mesh(
      new THREE.CylinderGeometry(3.85, 3.92, 0.15, 72),
      new THREE.MeshStandardMaterial({ map: tableTex, roughness: 0.42, metalness: 0.04 })
    );
    tableTop.position.y = 0.86;
    tableTop.castShadow = true;
    tableTop.receiveShadow = true;
    this.scene.add(tableTop);

    const outerGoldRim = new THREE.Mesh(
      new THREE.TorusGeometry(3.87, 0.032, 12, 96),
      new THREE.MeshStandardMaterial({ color: 0xc5ae82, metalness: 0.72, roughness: 0.3 })
    );
    outerGoldRim.rotation.x = Math.PI / 2;
    outerGoldRim.position.y = 0.93;
    this.scene.add(outerGoldRim);

    const innerGoldRim = new THREE.Mesh(
      new THREE.TorusGeometry(1.38, 0.022, 10, 64),
      new THREE.MeshStandardMaterial({ color: 0xc5ae82, metalness: 0.7, roughness: 0.32 })
    );
    innerGoldRim.rotation.x = Math.PI / 2;
    innerGoldRim.position.y = 0.95;
    this.scene.add(innerGoldRim);

    // 5. 中央任务事件台座 + 状态光环 + 高清大号 3D 事件卡
    const centerPedestal = new THREE.Mesh(
      new THREE.CylinderGeometry(1.25, 1.34, 0.07, 56),
      new THREE.MeshStandardMaterial({ color: 0xe6e1d7, roughness: 0.45 })
    );
    centerPedestal.position.y = 0.97;
    centerPedestal.receiveShadow = true;
    this.scene.add(centerPedestal);

    this.centerRingMat = new THREE.MeshStandardMaterial({
      color: 0x94a3b8,
      emissive: 0x94a3b8,
      emissiveIntensity: 0.25,
      roughness: 0.4,
    });
    const centerRing = new THREE.Mesh(new THREE.TorusGeometry(1.26, 0.028, 10, 64), this.centerRingMat);
    centerRing.rotation.x = Math.PI / 2;
    centerRing.position.y = 1.01;
    this.scene.add(centerRing);

    const initEvTex = createEventCardTexture("unknown", 1, false);
    const sideMat = new THREE.MeshStandardMaterial({ color: 0xd6d1c6, roughness: 0.5 });
    const topMat = new THREE.MeshStandardMaterial({ map: initEvTex, roughness: 0.35 });
    this.centerCardMesh = new THREE.Mesh(
      new THREE.BoxGeometry(1.55, 0.055, 0.98),
      [sideMat, sideMat, topMat, sideMat, sideMat, sideMat]
    );
    this.centerCardMesh.position.y = 1.05;
    this.centerCardMesh.castShadow = true;
    this.scene.add(this.centerCardMesh);
  }

  _seatAngle(seat) {
    return -Math.PI * 0.625 + (seat - 1) * (Math.PI / 4);
  }

  _buildAccessoryForMotif(motif, accentHex) {
    const g = new THREE.Group();
    const metalMat = new THREE.MeshStandardMaterial({ color: accentHex, metalness: 0.55, roughness: 0.32 });
    const darkMat = new THREE.MeshStandardMaterial({ color: 0x1e293b, roughness: 0.45 });
    const glassMat = new THREE.MeshStandardMaterial({
      color: 0xbae6fd, transparent: true, opacity: 0.45, roughness: 0.15, metalness: 0.2,
    });

    if (motif === "glasses_prism") {
      // 精密算师：细框双眼镜
      for (const x of [-0.095, 0.095]) {
        const frame = new THREE.Mesh(new THREE.BoxGeometry(0.14, 0.085, 0.025), metalMat);
        frame.position.set(x, 0.02, 0.27);
        g.add(frame);
        const lens = new THREE.Mesh(new THREE.BoxGeometry(0.11, 0.06, 0.03), glassMat);
        lens.position.set(x, 0.02, 0.27);
        g.add(lens);
      }
      const bridge = new THREE.Mesh(new THREE.BoxGeometry(0.06, 0.018, 0.02), metalMat);
      bridge.position.set(0, 0.025, 0.275);
      g.add(bridge);
    } else if (motif === "wolf_visor") {
      // 锋利猎手：暗色战术护目镜 + 尖耳廓
      const visor = new THREE.Mesh(new THREE.BoxGeometry(0.38, 0.09, 0.08), darkMat);
      visor.position.set(0, 0.03, 0.24);
      g.add(visor);
      for (const s of [-1, 1]) {
        const ear = new THREE.Mesh(new THREE.ConeGeometry(0.07, 0.19, 4), metalMat);
        ear.position.set(s * 0.17, 0.27, -0.02);
        ear.rotation.z = -s * 0.25;
        g.add(ear);
      }
    } else if (motif === "fox_mask") {
      // 微笑狐狸：立体双狐耳
      for (const s of [-1, 1]) {
        const ear = new THREE.Mesh(new THREE.ConeGeometry(0.085, 0.23, 4), metalMat);
        ear.position.set(s * 0.18, 0.28, 0.0);
        ear.rotation.z = -s * 0.32;
        g.add(ear);
      }
    } else if (motif === "compass_helm") {
      // 沉稳定海：额前星形罗盘冠饰
      const crest = new THREE.Mesh(new THREE.OctahedronGeometry(0.09, 0), metalMat);
      crest.position.set(0, 0.31, 0.05);
      crest.scale.set(1.2, 1.2, 0.5);
      g.add(crest);
    } else if (motif === "eye_monocle") {
      // 敏锐直觉派：右眼金属单片镜 + 侧发髻
      const mono = new THREE.Mesh(new THREE.TorusGeometry(0.075, 0.014, 8, 24), metalMat);
      mono.position.set(0.1, 0.02, 0.275);
      g.add(mono);
      const bun = new THREE.Mesh(new THREE.SphereGeometry(0.11, 14, 14), darkMat);
      bun.position.set(0, 0.22, -0.22);
      g.add(bun);
    } else if (motif === "dice_crown") {
      // 高危赌徒：三叉小金冠
      const base = new THREE.Mesh(new THREE.CylinderGeometry(0.16, 0.14, 0.07, 6), metalMat);
      base.position.set(0, 0.28, 0);
      g.add(base);
      for (let k = -1; k <= 1; k++) {
        const spike = new THREE.Mesh(new THREE.ConeGeometry(0.045, 0.12, 4), metalMat);
        spike.position.set(k * 0.1, 0.35, 0.03);
        g.add(spike);
      }
    } else if (motif === "shield_crest") {
      // 务实防线：利落短发帽檐 + 双肩护盾装饰
      const cap = new THREE.Mesh(new THREE.SphereGeometry(0.285, 20, 12, 0, Math.PI * 2, 0, Math.PI * 0.45), darkMat);
      cap.position.set(0, 0.03, -0.02);
      g.add(cap);
      const badge = new THREE.Mesh(new THREE.CylinderGeometry(0.07, 0.04, 0.03, 6), metalMat);
      badge.rotation.x = Math.PI / 2;
      badge.position.set(0, -0.34, 0.28);
      g.add(badge);
    } else if (motif === "mic_spark") {
      // 控场辩手：演播室头戴耳麦
      const band = new THREE.Mesh(new THREE.TorusGeometry(0.295, 0.018, 8, 28, Math.PI), darkMat);
      band.position.set(0, 0.02, 0);
      g.add(band);
      const boom = new THREE.Mesh(new THREE.CylinderGeometry(0.01, 0.01, 0.24, 8), metalMat);
      boom.position.set(0.22, -0.08, 0.15);
      boom.rotation.z = 0.7;
      boom.rotation.x = 0.6;
      g.add(boom);
    }
    return g;
  }

  _buildRefinedSeats() {
    const chairFrameMat = new THREE.MeshStandardMaterial({ color: 0x3f4959, roughness: 0.55, metalness: 0.2 });
    const chairCushionMat = new THREE.MeshStandardMaterial({ color: 0xd9d3c7, roughness: 0.82 });

    for (let seat = 1; seat <= 8; seat++) {
      const ang = this._seatAngle(seat);
      const root = new THREE.Group();
      const seatRadius = 4.92;
      root.position.set(Math.cos(ang) * seatRadius, 0.14, Math.sin(ang) * seatRadius);
      root.lookAt(0, 0.14, 0);

      // 角色与座椅容器（出局时平滑后退）
      const actorGroup = new THREE.Group();
      root.add(actorGroup);

      // 精修演播室扶手椅
      const cushion = new THREE.Mesh(new THREE.BoxGeometry(0.96, 0.11, 0.92), chairCushionMat);
      cushion.position.set(0, 0.48, -0.15);
      cushion.castShadow = true;
      actorGroup.add(cushion);

      const backrest = new THREE.Mesh(new THREE.BoxGeometry(0.96, 0.96, 0.12), chairCushionMat);
      backrest.position.set(0, 0.98, -0.58);
      backrest.rotation.x = -0.06;
      backrest.castShadow = true;
      actorGroup.add(backrest);

      for (const s of [-0.46, 0.46]) {
        const arm = new THREE.Mesh(new THREE.BoxGeometry(0.08, 0.28, 0.82), chairFrameMat);
        arm.position.set(s, 0.66, -0.16);
        actorGroup.add(arm);
      }

      // 精修角色上半身（修身外套 + 白色衬衫内搭 + 独立头部组）
      const torsoGroup = new THREE.Group();
      torsoGroup.position.set(0, 0.54, -0.08);
      actorGroup.add(torsoGroup);

      const bodyMat = new THREE.MeshStandardMaterial({ color: 0x64748b, roughness: 0.52 });
      const coat = new THREE.Mesh(new THREE.CylinderGeometry(0.31, 0.43, 0.84, 28), bodyMat);
      coat.position.set(0, 0.42, 0);
      coat.castShadow = true;
      torsoGroup.add(coat);

      const collar = new THREE.Mesh(
        new THREE.CylinderGeometry(0.14, 0.2, 0.14, 18),
        new THREE.MeshStandardMaterial({ color: 0xf8fafc, roughness: 0.45 })
      );
      collar.position.set(0, 0.84, 0.03);
      torsoGroup.add(collar);

      const headGroup = new THREE.Group();
      headGroup.position.set(0, 1.12, 0.02);
      torsoGroup.add(headGroup);

      const faceMat = new THREE.MeshStandardMaterial({ color: 0xfefefe, roughness: 0.45 });
      const head = new THREE.Mesh(new THREE.SphereGeometry(0.275, 28, 28), faceMat);
      head.rotation.y = -Math.PI / 2; // 让 Canvas 贴图正面朝向圆桌中心 (+Z)
      head.castShadow = true;
      headGroup.add(head);

      const accessorySlot = new THREE.Group();
      headGroup.add(accessorySlot);

      // 6 号神盾保护罩（半透明翡翠圆顶，生效时显形）
      const shieldDome = new THREE.Mesh(
        new THREE.SphereGeometry(0.95, 24, 18, 0, Math.PI * 2, 0, Math.PI * 0.65),
        new THREE.MeshStandardMaterial({
          color: 0x10b981,
          transparent: true,
          opacity: 0.16,
          roughness: 0.2,
          side: THREE.DoubleSide,
        })
      );
      shieldDome.position.set(0, 0.55, -0.05);
      shieldDome.visible = false;
      actorGroup.add(shieldDome);

      // 地面柔和发言聚光环
      const ring = new THREE.Mesh(
        new THREE.RingGeometry(0.68, 0.82, 40),
        new THREE.MeshBasicMaterial({ color: 0xd97706, side: THREE.DoubleSide, transparent: true, opacity: 0.0 })
      );
      ring.rotation.x = -Math.PI / 2;
      ring.position.set(0, 0.02, -0.1);
      actorGroup.add(ring);

      // 桌边高清铭牌（面向镜头/圆桌可读）
      const plaqueMat = new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 0.35 });
      const plaqueSide = new THREE.MeshStandardMaterial({ color: 0x334155, roughness: 0.5 });
      const plaque = new THREE.Mesh(
        new THREE.BoxGeometry(0.98, 0.34, 0.055),
        [plaqueSide, plaqueSide, plaqueSide, plaqueSide, plaqueMat, plaqueMat]
      );
      plaque.position.set(0, 1.05, 1.28);
      plaque.rotation.x = -0.26;
      plaque.castShadow = true;
      root.add(plaque);

      // 5 颗立体能量血柱（略靠桌心，完全不遮挡铭牌两行文字）
      const hpBars = [];
      for (let i = 0; i < 5; i++) {
        const pipMat = new THREE.MeshStandardMaterial({
          color: 0x2f7d65,
          emissive: 0x1b4d3e,
          emissiveIntensity: 0.15,
          roughness: 0.28,
        });
        const pip = new THREE.Mesh(new THREE.BoxGeometry(0.11, 0.14, 0.11), pipMat);
        pip.position.set((i - 2) * 0.155, 0.89, 1.64);
        pip.castShadow = true;
        root.add(pip);
        hpBars.push(pip);
      }

      // 主行动牌 3D 卡牌（暗置扣桌 / 翻牌直立）
      const cardSide = new THREE.MeshStandardMaterial({ color: 0xe2e8f0, roughness: 0.45 });
      const cardFrontMat = new THREE.MeshStandardMaterial({ map: this._getCardTex(0), roughness: 0.32 });
      const actionCard = new THREE.Mesh(
        new THREE.BoxGeometry(0.52, 0.72, 0.03),
        [cardSide, cardSide, cardSide, cardSide, cardFrontMat, cardFrontMat]
      );
      actionCard.position.set(0, 1.15, 1.98);
      actionCard.visible = false;
      actionCard.castShadow = true;
      root.add(actionCard);

      // 额外明打 5 号牌 3D 副卡
      const extra5Mat = new THREE.MeshStandardMaterial({ map: this._getCardTex(5), roughness: 0.32 });
      const extra5Card = new THREE.Mesh(
        new THREE.BoxGeometry(0.46, 0.64, 0.028),
        [cardSide, cardSide, cardSide, cardSide, extra5Mat, extra5Mat]
      );
      extra5Card.position.set(0.46, 1.12, 1.92);
      extra5Card.rotation.y = -0.25;
      extra5Card.visible = false;
      extra5Card.castShadow = true;
      root.add(extra5Card);

      this.scene.add(root);
      this.seatGroups.set(seat, {
        root,
        actorGroup,
        torsoGroup,
        headGroup,
        accessorySlot,
        bodyMat,
        faceMat,
        plaqueMat,
        cardFrontMat,
        actionCard,
        extra5Card,
        hpBars,
        ring,
        shieldDome,
        basePos: root.position.clone(),
        currentMotif: null,
        lastFaceKey: "",
        lastPlaqueKey: "",
        lastCardKey: "",
        isSpeaking: false,
        alive: true,
      });
    }
  }

  _buildRefinedHost() {
    const g = new THREE.Group();
    g.position.set(0, 0.14, -7.1);

    // 精修主持台（带高清「未知探险 · 现场主持台」铭牌）
    const podiumFront = new THREE.MeshStandardMaterial({ map: createHostPodiumTexture(), roughness: 0.42 });
    const podiumBody = new THREE.MeshStandardMaterial({ color: 0x2a3648, roughness: 0.55 });
    const podium = new THREE.Mesh(
      new THREE.BoxGeometry(1.75, 1.12, 0.72),
      [podiumBody, podiumBody, podiumBody, podiumBody, podiumFront, podiumBody]
    );
    podium.position.y = 0.56;
    podium.castShadow = true;
    g.add(podium);

    const podiumTop = new THREE.Mesh(
      new THREE.BoxGeometry(1.9, 0.07, 0.86),
      new THREE.MeshStandardMaterial({ color: 0xd6c7ac, roughness: 0.5 })
    );
    podiumTop.position.y = 1.15;
    g.add(podiumTop);

    // 鹅颈话筒
    const micStem = new THREE.Mesh(
      new THREE.CylinderGeometry(0.016, 0.02, 0.36, 10),
      new THREE.MeshStandardMaterial({ color: 0x1e293b, metalness: 0.6, roughness: 0.3 })
    );
    micStem.position.set(0.35, 1.33, 0.1);
    micStem.rotation.x = -0.3;
    g.add(micStem);

    const micHead = new THREE.Mesh(
      new THREE.SphereGeometry(0.055, 14, 14),
      new THREE.MeshStandardMaterial({ color: 0x475569, metalness: 0.7, roughness: 0.3 })
    );
    micHead.position.set(0.35, 1.5, 0.03);
    g.add(micHead);

    // 西装主持人
    const hostBody = new THREE.Mesh(
      new THREE.CylinderGeometry(0.32, 0.42, 0.92, 24),
      new THREE.MeshStandardMaterial({ color: 0x1e293b, roughness: 0.48 })
    );
    hostBody.position.set(0, 1.25, -0.45);
    hostBody.castShadow = true;
    g.add(hostBody);

    const hostHead = new THREE.Mesh(
      new THREE.SphereGeometry(0.28, 24, 24),
      new THREE.MeshStandardMaterial({ map: createFaceTexture("沉稳微笑", true, 0x334155), roughness: 0.42 })
    );
    hostHead.position.set(0, 1.9, -0.45);
    hostHead.rotation.y = -Math.PI / 2;
    hostHead.castShadow = true;
    g.add(hostHead);

    this.hostRing = new THREE.Mesh(
      new THREE.RingGeometry(0.95, 1.12, 40),
      new THREE.MeshBasicMaterial({ color: 0x334155, side: THREE.DoubleSide, transparent: true, opacity: 0.0 })
    );
    this.hostRing.rotation.x = -Math.PI / 2;
    this.hostRing.position.set(0, 0.02, -0.2);
    g.add(this.hostRing);

    this.hostGroup = g;
    this.scene.add(g);
  }

  _getCardTex(cardNum) {
    const key = Number(cardNum) || 0;
    if (!this._cardTexCache.has(key)) {
      this._cardTexCache.set(key, createActionCardTexture(key));
    }
    return this._cardTexCache.get(key);
  }

  _rebuildLinks(links) {
    while (this.linkGroup.children.length) {
      const obj = this.linkGroup.children.pop();
      obj.geometry?.dispose?.();
      obj.material?.dispose?.();
    }
    this.linkPulses = [];
    if (!links || !links.length) return;

    const colorMap = {
      attack: 0xc2410c,
      snipe: 0xc81e1e,
      inspect: 0x1d4ed8,
      vote: 0xb45309,
      shield: 0x047857,
    };

    for (const lnk of links) {
      if (lnk.from === lnk.to) continue;
      const s1 = this.seatGroups.get(lnk.from);
      const s2 = this.seatGroups.get(lnk.to);
      if (!s1 || !s2) continue;

      const col = colorMap[lnk.kind] || 0x1d4ed8;
      const p1 = s1.basePos.clone().setY(1.55);
      const p2 = s2.basePos.clone().setY(1.55);
      const mid = p1.clone().add(p2).multiplyScalar(0.5);
      mid.y = lnk.kind === "snipe" ? 3.2 : 2.65;

      const curve = new THREE.QuadraticBezierCurve3(p1, mid, p2);
      const radius = lnk.kind === "snipe" ? 0.042 : 0.028;
      const tube = new THREE.Mesh(
        new THREE.TubeGeometry(curve, 28, radius, 8, false),
        new THREE.MeshStandardMaterial({
          color: col,
          emissive: col,
          emissiveIntensity: 0.45,
          transparent: true,
          opacity: 0.88,
          roughness: 0.3,
        })
      );
      this.linkGroup.add(tube);

      // 飞行光珠
      const pulse = new THREE.Mesh(
        new THREE.SphereGeometry(radius * 2.4, 12, 12),
        new THREE.MeshBasicMaterial({ color: col })
      );
      this.linkGroup.add(pulse);
      this.linkPulses.push({ mesh: pulse, curve, offset: Math.random() });
    }
  }

  setVisible(visible) {
    this.active = visible;
    if (visible) {
      this.init();
      this.resize();
      if (this.lastState) this.update(this.lastState, this.lastView, this.lastCamMode, this.lastBeat);
      this._startLoop();
    } else {
      this._stopLoop();
    }
  }

  resize() {
    if (!this.renderer || !this.camera) return;
    const w = this.container.clientWidth || 960;
    const h = this.container.clientHeight || 540;
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
    this.renderer.setSize(w, h);
  }

  resetCameraToDirector() {
    this.userInteracting = false;
  }

  update(data, viewMode, cameraMode, activeBeat) {
    this.lastState = data;
    this.lastView = viewMode;
    this.lastCamMode = cameraMode;
    this.lastBeat = activeBeat;
    if (!this._inited || !data) return;

    // 1. 更新中央 3D 任务事件卡
    const curEvObj = (data.event_deck || []).find((e) => e.round === data.round_num);
    const isRevealed =
      data.phase !== "pre_open_mic" &&
      data.phase !== "action_select" &&
      curEvObj &&
      curEvObj.event !== "unknown";
    const shownKey = isRevealed
      ? curEvObj.event
      : viewMode === "god" && curEvObj
        ? curEvObj.event
        : "unknown";
    const evTexKey = `${data.round_num}|${shownKey}|${isRevealed}`;
    if (evTexKey !== this._eventTexKey) {
      this._eventTexKey = evTexKey;
      const tex = createEventCardTexture(shownKey, data.round_num, isRevealed);
      const topMat = this.centerCardMesh.material[2];
      topMat.map?.dispose?.();
      topMat.map = tex;
      topMat.needsUpdate = true;
      const st = EVENT_STYLE[shownKey] || EVENT_STYLE.unknown;
      this.centerRingMat.color.setHex(st.ring);
      this.centerRingMat.emissive.setHex(st.ring);
    }

    // 2. 更新 8 名玩家立像、配饰、面部表情、铭牌、3D 行动牌与血柱
    const speakerSeat = activeBeat?.speaker_seat ?? null;
    const summaries = data.round_summaries || [];
    const curSummary = summaries.find((s) => s.round === data.round_num);
    const revealedPlayed = curSummary ? curSummary.played_cards || {} : {};

    for (const p of data.players || []) {
      const slot = this.seatGroups.get(p.seat);
      if (!slot) continue;
      const motif = p.persona?.avatar_motif || "glasses_prism";
      const accentHex = SOFT_HEX[motif] || 0x64748b;

      // 首次绑定该席位专属 3D 配饰
      if (slot.currentMotif !== motif) {
        slot.currentMotif = motif;
        while (slot.accessorySlot.children.length) slot.accessorySlot.remove(slot.accessorySlot.children[0]);
        slot.accessorySlot.add(this._buildAccessoryForMotif(motif, accentHex));
      }

      slot.alive = p.alive;
      slot.isSpeaking = speakerSeat === p.seat;
      slot.bodyMat.color.setHex(p.alive ? accentHex : 0x9ca3af);
      slot.ring.material.opacity = slot.isSpeaking ? 0.88 : 0.0;
      slot.shieldDome.visible = Boolean(p.alive && p.round_shield_active && (viewMode === "god" || isRevealed));

      // 面部情感贴图按需刷新
      const emo = slot.isSpeaking && activeBeat?.emotion ? activeBeat.emotion : p.last_emotion;
      const faceKey = `${emo}|${p.alive}|${accentHex}`;
      if (faceKey !== slot.lastFaceKey) {
        slot.lastFaceKey = faceKey;
        const fTex = createFaceTexture(emo, p.alive, accentHex);
        slot.faceMat.map?.dispose?.();
        slot.faceMat.map = fTex;
        slot.faceMat.needsUpdate = true;
      }

      // 铭牌按需刷新
      let roleLabel = "未知";
      let roleColor = "#94a3b8";
      if (viewMode === "god" && p.role) {
        if (p.role === "linguistic") { roleLabel = "语言干扰"; roleColor = "#9f1239"; }
        else if (p.role === "action") { roleLabel = "行动干扰"; roleColor = "#c81e1e"; }
        else { roleLabel = "探险者"; roleColor = "#334155"; }
      } else if (p.public_revealed_role) {
        roleLabel = "行动干扰";
        roleColor = "#c81e1e";
      }
      const plaqueKey = `${p.seat}|${p.persona?.codename}|${roleLabel}|${p.alive}`;
      if (plaqueKey !== slot.lastPlaqueKey) {
        slot.lastPlaqueKey = plaqueKey;
        const pTex = createPlaqueTexture(p.seat, p.persona?.codename, roleLabel, roleColor, p.alive);
        slot.plaqueMat.map?.dispose?.();
        slot.plaqueMat.map = pTex;
        slot.plaqueMat.needsUpdate = true;
      }

      // 5 颗立体血柱
      slot.hpBars.forEach((pip, i) => {
        const on = i < p.hp && p.alive;
        pip.scale.y = on ? 1.0 : 0.18;
        pip.position.y = on ? 0.89 : 0.82;
        if (on) {
          const hpCol = p.hp <= 2 ? 0xc81e1e : 0x2f7d65;
          pip.material.color.setHex(hpCol);
          pip.material.emissive.setHex(hpCol);
          pip.material.emissiveIntensity = 0.2;
        } else {
          pip.material.color.setHex(0xd1d5db);
          pip.material.emissiveIntensity = 0;
        }
      });

      // 3D 实体行动牌（暗置扣桌 / 翻牌直立）
      const curCards = revealedPlayed[String(p.seat)] || [];
      let shownCard = null;
      let isStanding = false;
      let showExtra5 = false;
      if (curCards.length > 0) {
        shownCard = curCards[0];
        isStanding = true;
        showExtra5 = curCards.length > 1;
      } else if (viewMode === "god" && p.round_hidden_card) {
        shownCard = p.round_hidden_card;
        isStanding = false;
        showExtra5 = Boolean(p.round_extra_card5);
      } else if (p.round_used_any_card && data.phase === "reveal_resolve") {
        shownCard = 0; // 牌背
        isStanding = false;
      }

      if (shownCard !== null) {
        slot.actionCard.visible = true;
        const ck = String(shownCard);
        if (ck !== slot.lastCardKey) {
          slot.lastCardKey = ck;
          slot.cardFrontMat.map = this._getCardTex(shownCard);
          slot.cardFrontMat.needsUpdate = true;
        }
        // 亮牌直立展示，暗置平放桌面
        slot.actionCard.rotation.x = isStanding ? -0.18 : -Math.PI / 2;
        slot.actionCard.position.y = isStanding ? 1.18 : 0.96;
      } else {
        slot.actionCard.visible = false;
      }
      slot.extra5Card.visible = showExtra5;
    }

    // 3. 主持人高亮与 3D 战术弧线
    if (this.hostRing) {
      this.hostRing.material.opacity = activeBeat?.kind === "host" ? 0.78 : 0.0;
    }
    this._rebuildLinks(activeBeat?.links || []);

    // 4. 导演自动运镜
    if (!this.userInteracting) {
      const effCam = cameraMode === "auto" ? activeBeat?.camera || "wide" : cameraMode;
      if (activeBeat?.kind === "host" && cameraMode === "auto") {
        // 主持人控场：宽景兼顾主持台与圆桌
        this.camTargetPos.set(0, 6.2, 9.6);
        this.camTargetLook.set(0, 1.15, -1.6);
      } else if (effCam === "closeup" && speakerSeat && this.seatGroups.has(speakerSeat)) {
        // 电影感 3/4 正面推镜（同时可见发言角色、桌前亮牌和半张圆桌）
        const pos = this.seatGroups.get(speakerSeat).basePos;
        const inward = pos.clone().negate().normalize();
        const side = new THREE.Vector3(-inward.z, 0, inward.x);
        this.camTargetPos.set(
          pos.x + inward.x * 4.5 + side.x * 1.15,
          3.15,
          pos.z + inward.z * 4.5 + side.z * 1.15
        );
        this.camTargetLook.set(pos.x * 0.88, 1.42, pos.z * 0.88);
      } else {
        this.camTargetPos.set(0, 7.1, 10.6);
        this.camTargetLook.set(0, 0.85, 0.1);
      }
    }
  }

  _startLoop() {
    if (this.rafId) return;
    let lastRender = 0;
    const tick = (now = 0) => {
      this.rafId = requestAnimationFrame(tick);
      if (!this.active || !this.renderer) return;
      if (now - lastRender < 32) return;
      lastRender = now;
      const dt = Math.min(this.clock.getDelta(), 0.06);
      this.elapsed += dt;

      // 呼吸微动、发言前倾与出局座椅后退平滑插值
      for (const [seat, slot] of this.seatGroups.entries()) {
        const targetZ = slot.alive ? 0 : -0.65;
        slot.actorGroup.position.z += (targetZ - slot.actorGroup.position.z) * Math.min(1, dt * 5);

        const breath = slot.alive ? Math.sin(this.elapsed * 2.2 + seat * 0.9) * 0.015 : 0;
        const lean = slot.isSpeaking ? 0.12 : slot.alive ? 0 : -0.14;
        slot.torsoGroup.position.y = 0.54 + breath;
        slot.torsoGroup.rotation.x += (lean - slot.torsoGroup.rotation.x) * Math.min(1, dt * 6);

        if (slot.isSpeaking) {
          const s = 1 + Math.sin(this.elapsed * 6.5) * 0.06;
          slot.ring.scale.set(s, s, 1);
        } else {
          slot.ring.scale.set(1, 1, 1);
        }
      }

      // 3D 战术弧线光珠巡航动画
      for (const p of this.linkPulses) {
        const t = (this.elapsed * 0.55 + p.offset) % 1;
        p.mesh.position.copy(p.curve.getPoint(t));
      }

      if (!this.userInteracting) {
        this.camera.position.lerp(this.camTargetPos, 1 - Math.exp(-4.5 * dt));
        this.controls.target.lerp(this.camTargetLook, 1 - Math.exp(-5.0 * dt));
      }
      this.controls.update();
      this.renderer.render(this.scene, this.camera);
    };
    tick();
  }

  _stopLoop() {
    if (this.rafId) {
      cancelAnimationFrame(this.rafId);
      this.rafId = null;
    }
  }
}
