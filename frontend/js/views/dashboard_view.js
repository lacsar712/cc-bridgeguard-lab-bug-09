const BGDashboardView = {
  props: ["refreshKey"],
  data() {
    return { summary: null, error: "", filter: "" };
  },
  computed: {
    cards() {
      const s = this.summary || {};
      const chip = (s.paint_chip && s.paint_chip.chip) || "—";
      return [
        { label: "公链", value: s.chains ?? "—" },
        { label: "跨链桥", value: s.bridges ?? "—" },
        { label: "停用桥", value: s.closed_bridges ?? "—" },
        { label: "锁定意图", value: s.lock_intents ?? "—" },
        { label: "封存见证", value: s.sealed_witnesses ?? "—" },
        { label: "正式凭证", value: s.official_vouchers ?? "—" },
        { label: "赎回入账", value: s.posted_redeems ?? "—" },
        { label: (s.paint_title || "口径灯"), value: chip, drift: s.drift_detail || {} },
      ];
    },
    lampAligned() {
      return this.summary && this.summary.paint_chip ? this.summary.paint_chip.aligned : null;
    },
  },
  template: `
    <section class="panel bridge-panel">
      <header class="panel-head">
        <h2>运行总览</h2>
        <p class="hint">观测公链、桥路由、见证封存与铸造/赎回口径是否同账（停用桥挂意图即口径漂移）</p>
      </header>

      <details class="help-block">
        <summary>守卫口径说明</summary>
        <p>口径灯只反映接口真实账：停用桥下存在有效锁定意图时回报「口径漂移」，禁止强制刷绿。</p>
        <ul>
          <li>域：其它垂类行业 / web3 跨链桥资产铸赎</li>
          <li>停用桥新开意图整笔拒写，意图正式册零增</li>
          <li>漂移细项：停用桥挂账意图数 closed_bridge_intents</li>
        </ul>
      </details>

      <p v-if="error" class="err">{{ error }}</p>
      <p v-if="lampAligned === false" class="err">口径灯：停用桥仍挂有效意图，账实漂移，请核查停用桥意图册。</p>

      <div class="stat-grid">
        <div class="stat" v-for="c in cards" :key="c.label" :class="{ 'stat-drift': c.drift && c.drift.closed_bridge_intents > 0 }">
          <span>{{ c.label }}</span>
          <b>{{ c.value }}</b>
          <small v-if="c.drift && c.drift.closed_bridge_intents !== undefined">停用桥挂账意图 {{ c.drift.closed_bridge_intents }}</small>
        </div>
      </div>
    </section>
  `,
  async mounted() {
    await this.load();
  },
  watch: {
    refreshKey() {
      this.load();
    },
  },
  methods: {
    async load() {
      try {
        this.summary = await BridgeAPI.dashboard();
        this.error = "";
      } catch (e) {
        this.error = e.message;
      }
    },
  },
};
