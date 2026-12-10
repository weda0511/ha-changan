/* 长安 CS75 2018 款 车况 / 控车卡片 v1.8.1
 * 纯原生 HTMLElement，不依赖 Lit/HACS。
 * 2D 车模 = 官方 s301-18 分层资源包（云端 getFileSource v1.0.5）：
 *   car1.png 全开剖视底图 + 四门/引擎盖/后备箱/天窗/车窗图层随实车状态切换
 * 注：2018 款官方无 3D 车模（App 里 Car3D 组件被注释「暂时不上3D」），
 *     此前引用的 CS75 PLUS 车模不是实车造型，v1.7.0 已移除 3D 入口。
 * 底部 VIN 栏点击即复制（读「车辆识别代码」sensor）。
 * 用法：type: custom:changan-control
 */
class ChanganControlCard extends HTMLElement {
  static getStubConfig() {
    return {
      type: "custom:changan-control",
      title: "CS75 · 2018 款 · 灰色",
      entity_prefix: "",
      show_engine: true,
      car_view: "side",           // 备用静态图：side | 3q | top
      car_color: "gray",          // white | silver | gray | dark | custom
      car_image: "",
      car_filter: "",
      show_status_top: true,
      light_entity: "",
    };
  }

  setConfig(config) {
    if (!config) throw new Error("changan-control: 缺少配置");
    this.config = { ...this.constructor.getStubConfig(), ...config };
    this._prefix = this.config.entity_prefix || "";
    this._lastAction = this._lastAction || "";
    this._pending = null;
    clearTimeout(this._pendingTimer);
    this._built = false;
    this.render();
  }

  set hass(hass) {
    this._hass = hass;
    this.render();
  }

  getCardSize() {
    return 11;
  }

  /* ---- 静态资源：跟零跑一样直接引用 HA /local/ ---- */
  _img(name) {
    return `/local/changan-card/carimg/${name}?v=1.0.0`;
  }

  /* 官方 s301-18 分层车模资源包（云端 getFileSource 下载，v1.0.5） */
  _packImg(name) {
    return `/local/changan-card/s301-18/${name}?v=1.0.5`;
  }

  /* 车身开合状态：读「车身开合状态」sensor 属性（0=关 1=开），缺省按全关 */
  _bodyState() {
    if (!this._hass || !this._hass.states) return null;
    const key = Object.keys(this._hass.states).find(
      (id) => id.startsWith("sensor.") && id.includes("che_shen_kai_he_zhuang_tai")
    );
    if (!key) return null;
    const s = this._hass.states[key];
    if (!s || s.state === "unavailable" || s.state === "unknown") return null;
    return { entity_id: key, state: s.state, attrs: s.attributes || {} };
  }

  /* 车辆识别代码（VIN）：读「车辆识别代码」sensor */
  _vin() {
    if (!this._hass || !this._hass.states) return null;
    const exact = this._e("sensor", "che_liang_shi_bie_dai_ma");
    const hit = this._hass.states[exact]
      || this._hass.states[Object.keys(this._hass.states).find(
        (id) => id.startsWith("sensor.") && id.includes("shi_bie_dai_ma")) || ""];
    if (!hit || ["unavailable", "unknown", ""].includes(String(hit.state))) return null;
    return String(hit.state).trim().toUpperCase();
  }

  async _copyVin() {
    const vin = this._vin();
    if (!vin) {
      this._lastAction = "VIN 未取到（云端尚未返回车辆识别代码）";
      this.render();
      return;
    }
    let ok = false;
    try {
      await navigator.clipboard.writeText(vin);
      ok = true;
    } catch (_) {
      // 非 https / 无权限时兜底：临时 textarea + execCommand
      try {
        const ta = document.createElement("textarea");
        ta.value = vin;
        ta.style.cssText = "position:fixed;opacity:0;";
        document.body.appendChild(ta);
        ta.select();
        ok = document.execCommand("copy");
        ta.remove();
      } catch (_) { ok = false; }
    }
    this._lastAction = ok ? `VIN 已复制：${vin}` : `复制失败，请手动复制：${vin}`;
    this.render();
  }

  _carFilter() {
    const presets = {
      white: "none",
      silver: "grayscale(1) brightness(0.88)",
      gray: "grayscale(1) brightness(0.66) contrast(1.06)",
      dark: "grayscale(1) brightness(0.44) contrast(1.15)",
    };
    if (this.config.car_color === "custom") return this.config.car_filter || "none";
    return presets[this.config.car_color] || presets.gray;
  }

  /* 2D 状态俯视图：照 App 车控页「底图 + 状态图层」的做法 */
  _statusTop() {
    const lock = this._val("lock", "che_men_suo");
    const trunk = this._val("cover", "hou_bei_xiang");
    const win = this._val("switch", "che_chuang_liu_feng");
    const abnormal = lock === "unlocked" || trunk === "open" || win === "on";
    let lightOn = false;
    if (this.config.light_entity && this._hass && this._hass.states) {
      const st = this._hass.states[this.config.light_entity];
      lightOn = !!st && ["on", "1", "true"].includes(String(st.state).toLowerCase());
    }
    return {
      img: abnormal ? this._img("car-lookdown-doors.png") : this._img("car-top-normal.png"),
      abnormal,
      light: lightOn && !abnormal,
    };
  }

  /* 官方分层车模：car1(全开剖视) 底图 + 门/盖/箱/天窗/车窗按实车状态叠层 */
  _layerCar() {
    const body = this._bodyState();
    const a = body ? body.attrs : {};
    const g = (k) => {
      const v = a[k];
      return v === 0 || v === "0" ? 0 : v === 1 || v === "1" ? 1 : null;
    };
    const doors = [
      ["leftFrontDoor", "LF"],
      ["leftRearDoor", "LB"],
      ["rightFrontDoor", "RF"],
      ["rightRearDoor", "RB"],
    ];
    const layers = [`<img class="lay" src="${this._packImg("car1.png")}" alt="">`];
    for (const [field, name] of doors) {
      layers.push(`<img class="lay" src="${this._packImg(`${name}${g(field) ?? 0}.png`)}" alt="">`);
    }
    for (const [field, name] of [["hood", "hood"], ["trunk", "trunk"], ["sunroof", "dormer"]]) {
      layers.push(`<img class="lay" src="${this._packImg(`${name}${g(field) ?? 0}.png`)}" alt="">`);
    }
    // 车窗玻璃层：仅「窗关且门关」时叠上（官方包只有关窗态图层）
    const doorOf = { windowsLF: "leftFrontDoor", windowsLB: "leftRearDoor",
      windowsRF: "rightFrontDoor", windowsRB: "rightRearDoor" };
    for (const [wf, wn] of [["leftFrontDoorrWindow", "windowsLF"], ["leftRearDoorrWindow", "windowsLB"],
      ["rightFrontDoorrWindow", "windowsRF"], ["rightRearDoorrWindow", "windowsRB"]]) {
      const win = g(wf) ?? 0;
      const dOpen = (g(doorOf[wn]) ?? 0) === 1;
      if (win === 0 && !dOpen) {
        layers.push(`<img class="lay" src="${this._packImg(`${wn}0.png`)}" alt="">`);
      }
    }
    return { html: layers.join(""), state: body ? body.state : null };
  }

  _carHero2D() {
    const colorLabel = { white: "珍珠白", silver: "星河银", gray: "灰色", dark: "曜石黑", custom: "自定义" }[
      this.config.car_color
    ] || "灰色";
    const top = this._statusTop();
    const body = this._bodyState();
    let mainHtml;
    if (body) {
      // 官方分层车模（2018 款 CS75 实车造型，门/盖/箱/天窗随实车状态变化）
      const lay = this._layerCar();
      const stateText = lay.state === "有开启项" ? "有开启项" : "车况正常";
      const stateCls = lay.state === "有开启项" ? "alert" : "";
      mainHtml = `
        <div class="car-main">
          <div class="car-layers" style="filter:${this._escape(this._carFilter())}">${lay.html}</div>
          <span class="car-tag">CS75 · 2018 款 · ${this._escape(colorLabel)}</span>
          <span class="car-lay-state ${stateCls}">${stateText}</span>
        </div>`;
    } else {
      const builtin = {
        side: this._img("cs75-side.png"),
        "3q": this._img("cs75-3q.png"),
        top: this._img("car-top-normal.png"),
      }[this.config.car_view] || this._img("cs75-side.png");
      const src = this.config.car_image || builtin;
      mainHtml = `
        <div class="car-main">
          <img class="car-photo" src="${this._escape(src)}" alt="CS75" style="filter:${this._escape(this._carFilter())}">
          <span class="car-tag">CS75 · ${this._escape(colorLabel)}</span>
        </div>`;
    }
    return `
      <div class="car-hero">
        ${mainHtml}
        ${this.config.show_status_top ? `
        <div class="car-status">
          <div class="car-status-img">
            <img src="${this._escape(top.img)}" alt="车辆状态俯视图">
            ${top.light ? `<img class="layer-light" src="${this._escape(this._img("layer-light.png"))}" alt="灯光">` : ""}
          </div>
          <span class="car-status-label ${top.abnormal ? "alert" : ""}">${top.abnormal ? "有开启项" : "车况正常"}</span>
        </div>` : ""}
      </div>`;
  }

  /* ---- 最近一次控车执行结果（后端 sensor：上次控车结果）---- */
  _resultEntity() {
    if (!this._hass || !this._hass.states) return null;
    const exact = this._e("sensor", "shang_ci_kong_che_jie_guo");
    if (this._hass.states[exact]) return this._hass.states[exact];
    // entity_id 可能被 HA 截断/改写，做一次后缀兜底
    const key = Object.keys(this._hass.states).find(
      (id) => id.startsWith("sensor.") && id.includes("kong_che_jie_guo")
    );
    return key ? this._hass.states[key] : null;
  }

  _resultPanel() {
    const s = this._resultEntity();
    if (!s || !s.state || s.state === "暂无" || s.state === "unavailable") return "";
    const a = s.attributes || {};
    const phase = String(s.state);
    const good = phase === "执行成功";
    const bad = ["执行失败", "执行超时", "下发失败", "查询失败"].includes(phase);
    const busy = ["下发中", "已受理", "执行中", "已下发"].includes(phase);
    const cls = good ? "res-ok" : bad ? "res-bad" : busy ? "res-busy" : "res-neutral";
    const label = a.label || a.command || "控车指令";
    const detail = [a.status && `handleStatus: ${a.status}`, a.desc].filter(Boolean).join(" · ");
    return `<div class="result-panel ${cls}">
      <div class="res-head">
        <ha-icon icon="${good ? "mdi:check-circle" : bad ? "mdi:alert-circle" : "mdi:progress-clock"}"></ha-icon>
        <b>${this._escape(label)}</b>
        <span class="res-phase">${this._escape(phase)}</span>
        <span class="res-time">${this._escape(a.time || "")}</span>
      </div>
      ${detail ? `<div class="res-detail">${this._escape(detail)}</div>` : ""}
      ${a.request_id ? `<div class="res-id">requestId: ${this._escape(a.request_id)}</div>` : ""}
      <div class="res-note">下发只是云端受理，handleStatus = Completed 才是车端执行成功</div>
    </div>`;
  }

  /* ---- 实体读取 ---- */
  _discoverPrefix() {
    if (!this._hass || !this._hass.states) return this._prefix;
    const states = this._hass.states;
    if (this._prefix && states[`sensor.${this._prefix}che_kuang_geng_xin_shi_jian`]) return this._prefix;
    for (const id of Object.keys(states)) {
      if (id.startsWith("sensor.") && id.endsWith("che_kuang_geng_xin_shi_jian")) {
        this._prefix = id.slice(7, -"che_kuang_geng_xin_shi_jian".length);
        return this._prefix;
      }
    }
    return this._prefix;
  }

  _e(domain, suffix) {
    return this._prefix ? `${domain}.${this._prefix}${suffix}` : "";
  }

  _state(domain, suffix) {
    const id = this._e(domain, suffix);
    return id && this._hass && this._hass.states ? this._hass.states[id] : undefined;
  }

  _val(domain, suffix) {
    const s = this._state(domain, suffix);
    if (!s || ["unknown", "unavailable", "none", ""].includes(String(s.state).toLowerCase())) return null;
    return s.state;
  }

  _num(domain, suffix) {
    const v = this._val(domain, suffix);
    if (v === null) return null;
    const n = Number(v);
    return Number.isFinite(n) ? n : null;
  }

  _escape(v) {
    return String(v === undefined || v === null ? "" : v)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;")
      .replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  _fmt(v, digits) {
    return v === null ? "--" : Number(v).toFixed(digits === undefined ? 1 : digits);
  }

  /* 续航/油量：车辆停放时云端只回哨兵值（-1/0），传感器已回落到上次有效值
     并打 data_status 标记；从未拿到过真实值时显示「车辆休眠」，不显示裸 -- */
  _fuelDisplay(domain, suffix, unit, digits) {
    const v = this._num(domain, suffix);
    const s = this._state(domain, suffix);
    const stale = !!(s && s.attributes && s.attributes.data_status);
    if (v === null) return `<em class="dormant">车辆休眠</em>`;
    return `${this._fmt(v, digits)} ${unit}${stale ? `<span class="stale-tag">休眠</span>` : ""}`;
  }

  _timeText(raw) {
    if (!raw) return "--";
    const d = new Date(raw);
    if (Number.isNaN(d.getTime())) return this._escape(raw);
    const pad = (n) => String(n).padStart(2, "0");
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
  }

  _tyre(suffix, label) {
    const n = this._num("sensor", suffix);
    let cls = "tyre", hint = "";
    if (n === null) cls += " tyre-off";
    else if (n < 190 || n > 260) { cls += " tyre-alert"; hint = "异常"; }
    return `<div class="${cls}" data-entity-id="${this._escape(this._e("sensor", suffix))}">
      <span class="tyre-label">${label}</span>
      <span class="tyre-value">${this._fmt(n, 0)}</span>
      <span class="tyre-unit">kPa${hint ? ` · ${hint}` : ""}</span>
    </div>`;
  }

  _badge(label, text, cls) {
    return `<div class="badge ${cls || ""}"><span>${label}</span><b>${text}</b></div>`;
  }

  _statusBadges() {
    const lock = this._val("lock", "che_men_suo");
    const trunk = this._val("cover", "hou_bei_xiang");
    const win = this._val("switch", "che_chuang_liu_feng");
    return `<div class="badges">
      ${this._badge("车门", lock === "locked" ? "已锁" : lock === "unlocked" ? "未锁" : "--",
        lock === "unlocked" ? "badge-warn" : lock === "locked" ? "badge-ok" : "badge-off")}
      ${this._badge("后备箱", trunk === "closed" ? "已关" : trunk === "open" ? "已开" : "--",
        trunk === "open" ? "badge-warn" : trunk === "closed" ? "badge-ok" : "badge-off")}
      ${this._badge("车窗", win === "off" ? "关闭" : win === "on" ? "留缝" : "--",
        win === "on" ? "badge-warn" : win === "off" ? "badge-ok" : "badge-off")}
    </div>`;
  }

  _btn(key, label, icon, cls) {
    return `<button class="cmd ${cls || ""}" data-cmd="${key}"><ha-icon icon="${icon}"></ha-icon><span>${label}</span></button>`;
  }

  _run(key) {
    const eid = (d, s) => this._e(d, s);
    const action = {
      unlock: ["lock", "unlock", { entity_id: eid("lock", "che_men_suo") }, "解锁"],
      lock: ["lock", "lock", { entity_id: eid("lock", "che_men_suo") }, "上锁"],
      find: ["button", "press", { entity_id: eid("button", "xun_che") }, "寻车（闪灯鸣笛）"],
      trunk_open: ["cover", "open_cover", { entity_id: eid("cover", "hou_bei_xiang") }, "开启后备箱"],
      window_close: ["switch", "turn_off", { entity_id: eid("switch", "che_chuang_liu_feng") }, "关闭车窗"],
      window_slit: ["switch", "turn_on", { entity_id: eid("switch", "che_chuang_liu_feng") }, "车窗留缝"],
      ac_on: ["climate", "set_hvac_mode", { entity_id: eid("climate", "kong_diao"), hvac_mode: "cool" }, "开启空调"],
      ac_off: ["climate", "set_hvac_mode", { entity_id: eid("climate", "kong_diao"), hvac_mode: "off" }, "关闭空调"],
      engine_on: ["button", "press", { entity_id: eid("button", "fa_dong_ji_qi_dong") }, "远程启动发动机"],
      engine_off: ["button", "press", { entity_id: eid("button", "fa_dong_ji_xi_huo") }, "远程熄火"],
    }[key];
    if (!action) return;
    const [domain, service, data, label] = action;
    if (!data.entity_id) {
      this._lastAction = `未找到实体，无法下发「${label}」`;
      this.render();
      return;
    }
    if (this._hass && this._hass.callService) this._hass.callService(domain, service, data);
    const now = new Date();
    const pad = (n) => String(n).padStart(2, "0");
    this._lastAction = `已下发「${label}」 ${pad(now.getHours())}:${pad(now.getMinutes())}:${pad(now.getSeconds())} · 等待云端返回执行结果`;
    this._pending = null;
    clearTimeout(this._pendingTimer);
    this.render();
  }

  _onClick(ev) {
    const vinBar = ev.target.closest(".vin-bar");
    if (vinBar && this.contains(vinBar)) {
      ev.stopPropagation();
      this._copyVin();
      return;
    }
    const btn = ev.target.closest("button.cmd");
    if (btn && this.contains(btn)) {
      ev.stopPropagation();
      const key = btn.dataset.cmd;
      const dangerous = key === "engine_on" || key === "engine_off";
      if (dangerous && this._pending !== key) {
        this._pending = key;
        clearTimeout(this._pendingTimer);
        this._pendingTimer = setTimeout(() => { this._pending = null; this.render(); }, 5000);
        this.render();
        return;
      }
      this._run(key);
      return;
    }
    const target = ev.target.closest("[data-entity-id]");
    if (target && this.contains(target) && target.dataset.entityId) {
      ev.stopPropagation();
      this.dispatchEvent(new CustomEvent("hass-more-info", {
        detail: { entityId: target.dataset.entityId }, bubbles: true, composed: true,
      }));
    }
  }

  connectedCallback() {
    if (!this._bound) {
      this.addEventListener("click", this._onClick.bind(this));
      this._bound = true;
    }
  }

  /* ---- 骨架 ---- */
  _build() {
    this.innerHTML = `
      <ha-card>
        <div class="changan-card">
          <div class="car-slot"></div>
          <div class="content-slot"></div>
        </div>
        <style>
          .changan-card { padding: 16px 18px 18px; color: var(--primary-text-color); }
          .header { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 12px; }
          .title-wrap { display: flex; align-items: center; gap: 10px; }
          .car-icon { --mdc-icon-size: 30px; color: var(--primary-color); }
          .title { font-size: 19px; font-weight: 700; line-height: 1.2; }
          .subtitle { font-size: 12px; color: var(--secondary-text-color); margin-top: 2px; }
          .update-time { font-size: 12px; color: var(--secondary-text-color); white-space: nowrap; }
          .car-slot { position: relative; margin-bottom: 12px; }
          .car-hero { display: flex; align-items: center; gap: 14px; margin: 0 0 14px;
            padding: 8px 14px 6px; border-radius: 12px;
            background: linear-gradient(180deg, rgba(127,127,127,.08), rgba(127,127,127,0)); }
          .car-main { position: relative; flex: 1 1 auto; min-width: 0; display: flex; align-items: center; justify-content: center; }
          .car-photo { display: block; width: 100%; max-width: 440px; height: auto; max-height: 190px; object-fit: contain; }
          .car-layers { position: relative; width: 100%; max-width: 440px; aspect-ratio: 750 / 500; }
          .car-layers .lay { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: contain; }
          .car-lay-state { position: absolute; right: 6px; top: 2px; font-size: 11px; padding: 3px 9px;
            border-radius: 20px; background: rgba(127,127,127,.18); color: var(--secondary-text-color); }
          .car-lay-state.alert { color: #e07b00; background: rgba(224,123,0,.14); }
          .car-tag { position: absolute; left: 6px; bottom: 2px; font-size: 11px; padding: 3px 9px;
            border-radius: 20px; background: rgba(127,127,127,.18); color: var(--secondary-text-color); }
          .car-status { flex: 0 0 96px; display: flex; flex-direction: column; align-items: center; gap: 5px; }
          .car-status-img { position: relative; width: 74px; height: 158px; }
          .car-status-img img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: contain; }
          .car-status-img .layer-light { mix-blend-mode: screen; opacity: .85; }
          .car-status-label { font-size: 10px; color: var(--secondary-text-color); white-space: nowrap; }
          .car-status-label.alert { color: #e07b00; }
          .message { padding: 12px; border-radius: 8px; background: rgba(255,152,0,.12); font-size: 13px; }
          .main-row { display: flex; align-items: center; justify-content: space-between; gap: 16px; flex-wrap: wrap;
            padding: 14px 16px; border-radius: 12px; background: var(--secondary-background-color, rgba(127,127,127,.08)); }
          .odo { display: flex; align-items: baseline; gap: 6px; cursor: pointer; }
          .odo-label { font-size: 12px; color: var(--secondary-text-color); }
          .odo-value { font-size: 32px; font-weight: 700; letter-spacing: -.5px; }
          .odo-unit { font-size: 13px; color: var(--secondary-text-color); }
          .metrics { display: flex; gap: 16px; flex-wrap: wrap; }
          .metric { display: flex; align-items: center; gap: 5px; font-size: 13px; cursor: pointer; }
          .metric ha-icon { --mdc-icon-size: 17px; color: var(--primary-color); }
          .metric span { color: var(--secondary-text-color); }
          .metric b { font-weight: 600; }
          .metric b em.dormant { font-style: normal; color: var(--secondary-text-color); font-weight: 600; }
          .metric b .stale-tag { font-size: 10px; padding: 1px 5px; border-radius: 6px; background: rgba(127,127,127,.18); color: var(--secondary-text-color); margin-left: 4px; font-weight: 400; }
          .dormant-hint { font-size: 11px; color: var(--secondary-text-color); margin: -4px 0 4px; }
          .badges { display: flex; gap: 8px; margin: 12px 0; flex-wrap: wrap; }
          .badge { flex: 1; min-width: 92px; display: flex; justify-content: space-between; align-items: center;
            padding: 7px 11px; border-radius: 8px; font-size: 12px; background: rgba(127,127,127,.09); }
          .badge span { color: var(--secondary-text-color); }
          .badge b { font-weight: 600; }
          .badge-ok b { color: #2e9e4f; }
          .badge-warn b { color: #e07b00; }
          .badge-off b { color: var(--secondary-text-color); }
          .result-panel { margin: 10px 0 2px; padding: 9px 12px; border-radius: 9px; font-size: 12px;
            border: 1px solid rgba(127,127,127,.2); background: rgba(127,127,127,.06); }
          .res-head { display: flex; align-items: center; gap: 7px; flex-wrap: wrap; }
          .res-head ha-icon { --mdc-icon-size: 16px; }
          .res-head b { font-weight: 600; }
          .res-phase { padding: 1px 8px; border-radius: 20px; background: rgba(127,127,127,.16); }
          .res-time { margin-left: auto; color: var(--secondary-text-color); font-size: 11px; }
          .res-detail, .res-id, .res-note { margin-top: 4px; color: var(--secondary-text-color); font-size: 11px; word-break: break-all; }
          .res-note { opacity: .8; }
          .res-ok { border-color: rgba(46,158,79,.4); background: rgba(46,158,79,.09); }
          .res-ok ha-icon, .res-ok .res-phase { color: #2e9e4f; }
          .res-bad { border-color: rgba(198,40,40,.4); background: rgba(198,40,40,.08); }
          .res-bad ha-icon, .res-bad .res-phase { color: #c62828; }
          .res-busy { border-color: rgba(3,155,229,.4); background: rgba(3,155,229,.08); }
          .res-busy ha-icon, .res-busy .res-phase { color: var(--primary-color); }
          .tyre-title, .cmd-title { font-size: 13px; font-weight: 600; margin: 14px 0 8px; }
          .tyre-title span { font-weight: 400; font-size: 11px; color: var(--secondary-text-color); margin-left: 6px; }
          .tyre-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; position: relative; }
          .car-shape { position: absolute; inset: 0; display: flex; align-items: center; justify-content: center; pointer-events: none; opacity: .13; }
          .car-shape ha-icon { --mdc-icon-size: 74px; }
          .tyre { position: relative; z-index: 1; display: flex; flex-direction: column; gap: 1px;
            padding: 9px 12px; border-radius: 9px; border: 1px solid rgba(127,127,127,.18);
            background: var(--ha-card-background, var(--card-background-color, #fff)); cursor: pointer; }
          .tyre-label { font-size: 11px; color: var(--secondary-text-color); }
          .tyre-value { font-size: 21px; font-weight: 700; line-height: 1.15; }
          .tyre-unit { font-size: 10px; color: var(--secondary-text-color); }
          .tyre-alert { border-color: #e53935; background: rgba(229,57,53,.09); }
          .tyre-alert .tyre-value, .tyre-alert .tyre-unit { color: #e53935; }
          .tyre-off .tyre-value { color: var(--secondary-text-color); }
          .cmd-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; }
          .cmd { display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 4px;
            min-height: 58px; padding: 7px 4px; border: 1px solid rgba(127,127,127,.22); border-radius: 9px;
            background: rgba(127,127,127,.06); color: var(--primary-text-color); cursor: pointer;
            font-size: 11px; font-family: inherit; transition: background .15s, transform .1s; }
          .cmd:hover { background: rgba(127,127,127,.15); }
          .cmd:active { transform: scale(.96); }
          .cmd ha-icon { --mdc-icon-size: 19px; }
          .cmd-primary { background: rgba(3,155,229,.13); border-color: rgba(3,155,229,.4); }
          .cmd-primary ha-icon { color: var(--primary-color); }
          .danger-title { color: #c62828; }
          .engine-grid { grid-template-columns: repeat(2, 1fr); }
          .cmd-danger { border-color: rgba(198,40,40,.35); background: rgba(198,40,40,.07); }
          .cmd-confirm { border-color: #c62828; background: rgba(198,40,40,.2); font-weight: 700; color: #c62828; }
          .feedback { margin-top: 10px; padding: 8px 11px; border-radius: 7px; font-size: 12px; background: rgba(3,155,229,.1); }
          .feedback-warn { background: rgba(198,40,40,.1); color: #c62828; }
          .vin-bar { margin-top: 12px; display: flex; align-items: center; gap: 8px;
            padding: 8px 12px; border-radius: 8px; cursor: pointer; user-select: all;
            border: 1px dashed rgba(127,127,127,.3); background: rgba(127,127,127,.05);
            font-size: 12px; color: var(--secondary-text-color); }
          .vin-bar:hover { background: rgba(127,127,127,.12); }
          .vin-bar b { font-weight: 600; letter-spacing: 1px; color: var(--primary-text-color);
            font-family: var(--code-font-family, monospace); word-break: break-all; }
          .vin-bar ha-icon { --mdc-icon-size: 15px; margin-left: auto; flex: 0 0 auto; }
          .vin-bar .vin-hint { flex: 0 0 auto; font-size: 10px; opacity: .75; }
          @media (max-width: 520px) {
            .cmd-grid { grid-template-columns: repeat(2, 1fr); }
            .main-row { flex-direction: column; align-items: flex-start; }
            .car-status { flex-basis: 76px; }
            .car-status-img { width: 58px; height: 126px; }
            .car-photo { max-height: 148px; }
          }
        </style>
      </ha-card>`;
    this._content = this.querySelector(".content-slot");
    this._built = true;
  }

  render() {
    if (!this._hass || !this.config) return;
    if (!this._built) this._build();
    this._discoverPrefix();
    const odo = this._num("sensor", "zong_li_cheng");
    const temp = this._num("sensor", "che_nei_wen_du");
    const speed = this._num("sensor", "che_su");
    const alt = this._num("sensor", "hai_ba");
    const rangeKm = this._num("sensor", "sheng_yu_xu_hang_li_cheng");
    const fuelPct = this._num("sensor", "sheng_yu_you_liang");
    const upd = this._val("sensor", "che_kuang_geng_xin_shi_jian");
    const found = !!this._prefix;
    const pendingEngine = this._pending === "engine_on" || this._pending === "engine_off";
    const engineOnLabel = this._pending === "engine_on" ? "再次点击确认启动" : "远程启动";
    const engineOffLabel = this._pending === "engine_off" ? "再次点击确认熄火" : "远程熄火";

    this._content.innerHTML = `
      <div class="header">
        <div class="title-wrap">
          <ha-icon class="car-icon" icon="mdi:car"></ha-icon>
          <div>
            <div class="title">${this._escape(this.config.title)}</div>
            <div class="subtitle">${found ? "车况已连接 · 官方分层车模" : "未发现长安实体"}</div>
          </div>
        </div>
        <div class="update-time">${this._timeText(upd)}</div>
      </div>

      ${this._carHero2D()}
      ${this._resultPanel()}

      ${!found ? `<div class="message">未找到长安实体。请在卡片配置里填 entity_prefix（例如 13800000000_），或检查集成是否已加载。</div>` : `
      <div class="main-row">
        <div class="odo">
          <span class="odo-label">总里程</span>
          <span class="odo-value" data-entity-id="${this._escape(this._e("sensor", "zong_li_cheng"))}">${this._fmt(odo, 1)}</span>
          <span class="odo-unit">km</span>
        </div>
        <div class="metrics">
          <div class="metric" data-entity-id="${this._escape(this._e("sensor", "sheng_yu_xu_hang_li_cheng"))}">
            <ha-icon icon="mdi:map-marker-distance"></ha-icon><span>续航</span><b>${this._fuelDisplay("sensor", "sheng_yu_xu_hang_li_cheng", "km", 0)}</b>
          </div>
          <div class="metric" data-entity-id="${this._escape(this._e("sensor", "sheng_yu_you_liang"))}">
            <ha-icon icon="mdi:fuel"></ha-icon><span>油量</span><b>${this._fuelDisplay("sensor", "sheng_yu_you_liang", "%", 0)}</b>
          </div>
          <div class="metric" data-entity-id="${this._escape(this._e("sensor", "che_nei_wen_du"))}">
            <ha-icon icon="mdi:thermometer"></ha-icon><span>车内</span><b>${this._fmt(temp)} °C</b>
          </div>
          <div class="metric" data-entity-id="${this._escape(this._e("sensor", "che_su"))}">
            <ha-icon icon="mdi:speedometer"></ha-icon><span>车速</span><b>${this._fmt(speed)} km/h</b>
          </div>
          <div class="metric" data-entity-id="${this._escape(this._e("sensor", "hai_ba"))}">
            <ha-icon icon="mdi:image-filter-hdr"></ha-icon><span>海拔</span><b>${this._fmt(alt)} m</b>
          </div>
        </div>
      </div>

      ${rangeKm === null && fuelPct === null ? `<div class="dormant-hint">车辆熄火休眠中，云端暂无续航/油量数据 · 打火行驶后自动恢复</div>` : ""}

      ${this._statusBadges()}

      <div class="tyre-title">胎压 <span>kPa · 参考区间 190–260</span></div>
      <div class="tyre-grid">
        ${this._tyre("zuo_qian_tai_ya", "左前")}
        ${this._tyre("you_qian_tai_ya", "右前")}
        <div class="car-shape"><ha-icon icon="mdi:car-outline"></ha-icon></div>
        ${this._tyre("zuo_hou_tai_ya", "左后")}
        ${this._tyre("you_hou_tai_ya", "右后")}
      </div>

      <div class="cmd-title">远程控车</div>
      <div class="cmd-grid">
        ${this._btn("unlock", "解锁", "mdi:lock-open-variant", "cmd-primary")}
        ${this._btn("lock", "上锁", "mdi:lock", "")}
        ${this._btn("find", "寻车", "mdi:car-emergency", "")}
        ${this._btn("trunk_open", "开后备箱", "mdi:car-back", "")}
        ${this._btn("ac_on", "空调开", "mdi:snowflake", "")}
        ${this._btn("ac_off", "空调关", "mdi:snowflake-off", "")}
        ${this._btn("window_close", "关窗", "mdi:window-closed-variant", "")}
        ${this._btn("window_slit", "留缝", "mdi:window-open-variant", "")}
      </div>
      ${this.config.show_engine ? `
      <div class="cmd-title danger-title">危险操作 · 需二次确认</div>
      <div class="cmd-grid engine-grid">
        ${this._btn("engine_on", engineOnLabel, "mdi:engine-outline", this._pending === "engine_on" ? "cmd-confirm" : "cmd-danger")}
        ${this._btn("engine_off", engineOffLabel, "mdi:engine-off-outline", this._pending === "engine_off" ? "cmd-confirm" : "cmd-danger")}
      </div>` : ""}
      ${this._lastAction ? `<div class="feedback">${this._escape(this._lastAction)}</div>` : ""}
      ${pendingEngine ? `<div class="feedback feedback-warn">发动机远程指令会真实启动/停止车辆，请在确认车周围安全后 5 秒内再次点击。</div>` : ""}
      <div class="vin-bar" title="点击复制 VIN">
        <span>VIN</span><b>${this._escape(this._vin() || "--")}</b>
        <ha-icon icon="mdi:content-copy"></ha-icon><span class="vin-hint">点击复制</span>
      </div>
      `}
    `;
  }
}

customElements.define("changan-control", ChanganControlCard);
window.customCards = window.customCards || [];
window.customCards.push({
  type: "changan-control",
  name: "长安车况与控车",
  description: "CS75 2018 款车况总览、官方分层车模、远程控车与 VIN 复制",
});
