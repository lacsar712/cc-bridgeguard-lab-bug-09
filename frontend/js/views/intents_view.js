const BGIntentsView = {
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
        <h2>锁定意图</h2>
        <p class="hint">跨链桥铸赎守卫 · 锁定意图视图（停用桥禁开新意图，整笔拒写不入正式册）</p>
        <input class="filter" v-model="filter" placeholder="筛选关键字…" />
      </header>

      <details class="help-block">
        <summary>守卫台说明 · 锁定意图</summary>
        <p>新开锁定意图前同闸校验所属桥停用态：桥为 closed 时整笔拒写，意图正式册禁止增号，禁止偷开意图或挂影子草案。</p>
        <ul>
          <li>域：其它垂类行业 / web3 跨链桥资产铸赎</li>
          <li>停用拦截写回意图服务，非桥页高亮粉饰</li>
          <li>桥状态取自跨链桥接口真实值，停用桥标红</li>
        </ul>
      </details>
      <p v-if="error" class="err">{{ error }}</p>

        <table class="data-table" v-if="filtered.length">
          <thead>
            <tr><th>ID</th><th>意图号</th><th>所属桥</th><th>桥状态</th><th>意图状态</th><th>金额(wei)</th><th>备注</th></tr>
          </thead>
          <tbody>
            <tr v-for="r in filtered" :key="r.id">
              <td>{{ r.id }}</td>
              <td class="mono">{{ r.intent_code }}</td>
              <td class="mono">{{ r.bridge_title }}</td>
              <td><span :class="['badge', r.bridge_status === 'open' ? 'bridge-open' : (r.bridge_status === 'closed' ? 'bridge-closed' : 'bridge-throttled')]">{{ r.bridge_status || '—' }}</span></td>
              <td>{{ r.status }}</td>
              <td class="mono">{{ r.amount_wei }}</td>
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
        this.rows = await BridgeAPI.list_intents();
        this.error = '';
      } catch (e) { this.error = e.message; }
    },
  },
};
