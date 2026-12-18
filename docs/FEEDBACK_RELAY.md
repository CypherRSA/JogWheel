# In-App Feedback Relay Setup (No GitHub Account Required for Users)

JogWheel lets DJs send bug reports and feature suggestions directly from **Settings -> Feedback & bug reports** without needing a GitHub account.

## How It Works

1. The user fills out the form in JogWheel and clicks **Send report**.
2. JogWheel sends an HTTPS POST request with JSON (`category`, `title`, `details`, `contact`, `diagnostics`) to `FEEDBACK_URL` in `jogwheel/version.py`.
3. A free Cloudflare Worker validates the payload and creates a labeled GitHub Issue (`bug` or `enhancement`) on `CypherRSA/JogWheel` using your server-side GitHub token.

## Step 1: Create a Fine-Grained GitHub Token

1. On GitHub, open **Settings -> Developer settings -> Personal access tokens -> Fine-grained tokens**.
2. Scope it **only** to the `CypherRSA/JogWheel` repository with **Issues: Read and write** permission.

## Step 2: Deploy the Free Cloudflare Worker

1. Create a new Worker in the Cloudflare dashboard and paste this code:

    export default {
      async fetch(request, env) {
        if (request.method !== "POST") {
          return new Response("Method not allowed", { status: 405 });
        }
        let data;
        try {
          data = await request.json();
        } catch {
          return new Response("Invalid JSON", { status: 400 });
        }
        if (data.app !== "JogWheel" || !data.title || !data.details) {
          return new Response("Missing fields", { status: 400 });
        }
        const isBug = data.category === "bug";
        const label = isBug ? "bug" : "enhancement";
        const prefix = isBug ? "[Bug]" : "[Suggestion]";
        const title = `${prefix} ${String(data.title).slice(0, 120)}`;
        const bodyParts = [
          String(data.details).slice(0, 4000),
          data.contact ? `\n**Contact:** ${String(data.contact).slice(0, 120)}` : "",
          data.diagnostics ? `\n### Diagnostics\n${String(data.diagnostics).slice(0, 3000)}` : "",
        ].filter(Boolean);

        const gh = await fetch("https://api.github.com/repos/CypherRSA/JogWheel/issues", {
          method: "POST",
          headers: {
            "Authorization": `Bearer ${env.GITHUB_TOKEN}`,
            "Accept": "application/vnd.github+json",
            "User-Agent": "JogWheel-Feedback-Relay",
            "Content-Type": "application/json",
          },
          body: JSON.stringify({ title, body: bodyParts.join("\n"), labels: [label, "in-app"] }),
        });
        if (!gh.ok) {
          return new Response("Upstream error", { status: 502 });
        }
        return Response.json({ ok: true });
      },
    };

2. In the Worker's **Settings -> Variables and Secrets**, add an encrypted secret named `GITHUB_TOKEN` with your fine-grained token.
3. Copy your Worker URL (for example `https://jogwheel-feedback.<subdomain>.workers.dev`), paste it into `FEEDBACK_URL` in `jogwheel/version.py`, commit, and push a release tag.
