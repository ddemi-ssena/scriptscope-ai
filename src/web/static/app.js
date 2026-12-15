// ScriptScope demo page (Feature 8). All report text is shown through Vue text
// interpolation, never v-html: titles, headings, names and the model's
// assessment are untrusted.
const POLL_MS = 2000;
const FEATURE_LABELS = {
  scene_count: "scenes",
  median_scene_words: "median scene words",
  short_scene_share: "short scenes (under 50 words)",
  long_scene_share: "long scenes (over 500 words)",
  int_share: "interior scenes",
  night_share: "night scenes",
  dialogue_scene_share: "scenes with dialogue",
  speeches_per_scene: "speeches per scene",
  character_count: "speaking characters",
  top_speech_share: "top speaker's share of speeches",
  graph_density: "character network density",
  valence_beginning: "valence, first third",
  valence_middle: "valence, middle third",
  valence_end: "valence, last third",
  ending_shift: "ending shift (last third minus middle)",
  turning_points: "turning points",
  emotion_diversity: "emotion diversity (0-1)",
};
const FUNCTIONS = ["setup", "conflict", "revelation", "decision", "action", "transition", "resolution"];
for (const f of FUNCTIONS) FEATURE_LABELS[`${f}_share`] = `${f} scenes`;
const SHARES = new Set(["short_scene_share", "long_scene_share", "int_share", "night_share",
  "dialogue_scene_share", "top_speech_share", ...FUNCTIONS.map(f => `${f}_share`)]);
const SIGNED = new Set(["valence_beginning", "valence_middle", "valence_end", "ending_shift"]);

Vue.createApp({
  data() {
    return {
      source: "file",
      file: null,
      imdbId: "",
      useLlm: false,
      tagger: "none",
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
        form.append("tagger", this.tagger);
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
        this.statusText = job.total && !job.tagging_done
          ? `Tagging scenes ${job.tagged}/${job.total}... ${this.elapsed} s`
          : `Analysing... ${this.elapsed} s`;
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
    featureLabel(name) {
      return FEATURE_LABELS[name] || name;
    },
    featureValue(name, value) {  // mirrors format_value in src/report/norms.py
      if (SHARES.has(name)) return this.pct(value);
      if (SIGNED.has(name)) return this.signed(value);
      if (name === "graph_density" || name === "emotion_diversity") return value.toFixed(2);
      if (name === "speeches_per_scene") return value.toFixed(1);
      return this.number(Math.round(value));
    },
    counts(mapping) {
      return Object.entries(mapping).map(([name, count]) => `${name} ${count}`).join(", ");
    },
  },
}).mount("#app");
