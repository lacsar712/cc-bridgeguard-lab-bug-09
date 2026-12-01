const BGBridgesView = {
  props: ["refreshKey"],
  data() {
    return { rows: [], error: '', note: '', filter: '' };
  },
  computed: {
    filtered() {
      if (!this.filter) return this.rows;
      const f = this.filter.toLowerCase();
      return this.rows.filter(r => JSON.stringify(r).toLowerCase().includes(f));
    },
  },
  template: `
    <section class="panel bridge-panel">
      <header class="panel-head">
        <h2>跨链桥</h2>
        <p class="hint">跨链桥铸赎守卫 · 跨链桥视图（停用桥禁开意图，桥态如实回报）</p>
        <input class="filter" v-model="filter" placeholder="筛选关键字…" />
      </header>

      <details class="help-block">
        <summary>守卫台说明 · 跨链桥</summary>
        <p>本页如实回报跨链桥状态。停用桥（closed）禁止新开锁定意图，写口整笔拒写；桥态以接口真实值为准，禁止把停用桥映成可开假绿。</p>
        <ul>
          <li>域：其它垂类行业 / web3 跨链桥资产铸赎</li>
          <li>停用拦截回写锁定意图册，不做页面高亮粉饰</li>
          <li>停用桥附停用时刻（沿革册停桥留痕）</li>
        </ul>
      </details>
      <p v-if="error" class="err">{{ error }}</p>

        <table class="data-table" v-if="filtered.length">
          <thead>
            <tr><th>ID</th><th>桥码</th><th>名称</th><th>桥状态</th><th>停用时刻</th><th>备注</th></tr>
          </thead>
          <tbody>
            <tr v-for="r in filtered" :key="r.id">
              <td>{{ r.id }}</td>
              <td class="mono">{{ r.bridge_code }}</td>
              <td>{{ r.title }}</td>
              <td><span :class="['badge', r.status === 'open' ? 'bridge-open' : (r.status === 'closed' ? 'bridge-closed' : 'bridge-throttled')]">{{ r.status }}</span></td>
              <td class="mono">{{ r.status === 'closed' && r.disabled_at ? new Date(r.disabled_at * 1000).toLocaleString() : '—' }}</td>
              <td>{{ r.note || '—' }}</td>
            </tr>
          </tbody>
        </table>
        <p v-else class="hint">暂无记录</p>
    </section>
  `,
  async mounted() { await this.reload(); },
  watch: { refreshKey() { this.reload(); } },
  methods: {
    async reload() {
      try {
        this.rows = await BridgeAPI.list_bridges();
        this.error = '';
      } catch (e) { this.error = e.message; }
    },
  },
};
