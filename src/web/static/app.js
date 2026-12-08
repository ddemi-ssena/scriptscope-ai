// ScriptScope demo page (Feature 8). All report text is shown through Vue text
// interpolation, never v-html: titles, headings, names and the model's
// assessment are untrusted.
const POLL_MS = 2000;

Vue.createApp({
  data() {
    return {
      source: "file",
      file: null,
      imdbId: "",
      useLlm: false,
      running: false,
      startedAt: 0,
      elapsed: 0,
      statusText: "",
      error: "",
      report: null,
      jobId: "",
    };
  },
  methods: {
    onFile(event) {
      this.file = event.target.files[0] || null;
    },
    async analyse() {
      this.error = "";
      const form = new FormData();
      if (this.source === "file") {
        if (!this.file) return this.fail("Choose a .txt or .pdf file first.");
        form.append("file", this.file);
      } else {
        if (!this.imdbId) return this.fail("Enter an IMDb id such as tt0134273.");
        form.append("imdb_id", this.imdbId);
      }
      form.append("use_llm", this.useLlm ? "true" : "false");
      let job;
      try {
        job = await this.request("/api/jobs", { method: "POST", body: form });
      } catch (error) {
        return this.fail(error.message);
      }
      this.report = null;
      this.jobId = job.job_id;
      this.running = true;
      this.startedAt = Date.now();
      this.statusText = "Analysing...";
      setTimeout(() => this.poll(), POLL_MS);
    },
    async poll() {
      let job;
      try {
        job = await this.request(`/api/jobs/${this.jobId}`);
      } catch (error) {
        this.running = false;
        return this.fail(error.message);
      }
      this.elapsed = Math.round((Date.now() - this.startedAt) / 1000);
      if (job.status === "running") {
        this.statusText = `Analysing... ${this.elapsed} s`;
        setTimeout(() => this.poll(), POLL_MS);
      } else if (job.status === "failed") {
        this.running = false;
        this.fail(job.error);
      } else {
        await this.loadReport();
      }
    },
    async loadReport() {
      try {
        this.report = await this.request(`/api/jobs/${this.jobId}/report`);
      } catch (error) {
        this.running = false;
        return this.fail(error.message);
      }
      this.running = false;
      this.statusText = `Report ready after ${this.elapsed} s.`;
      await Vue.nextTick();
      this.$refs.heading.focus();
    },
    async request(url, options) {
      let response;
      try {
        response = await fetch(url, options);
      } catch {
        throw new Error("Could not reach the ScriptScope server. Is `python -m src.web.app` running?");
      }
      const body = await response.json().catch(() => ({}));
      if (!response.ok) {
        const detail = Array.isArray(body.detail) ? body.detail.map(d => d.msg).join("; ") : body.detail;
        throw new Error(detail || `The server answered ${response.status}.`);
      }
      return body;
    },
    async fail(message) {
      this.statusText = "";
      this.error = message;
      await Vue.nextTick();
      this.$refs.alert.focus();
    },
    chartUrl(name) {
      return `/api/jobs/${this.jobId}/charts/${name}`;
    },
    pct(share) {
      return `${Math.round(share * 100)}%`;
    },
    signed(value, digits = 2) {
      return (value >= 0 ? "+" : "") + value.toFixed(digits);
    },
    number(value) {
      return value.toLocaleString("en-US");
    },
    counts(mapping) {
      return Object.entries(mapping).map(([name, count]) => `${name} ${count}`).join(", ");
    },
  },
}).mount("#app");
