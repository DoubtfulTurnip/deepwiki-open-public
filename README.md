# DeepWiki Open

A self-hosted web app that turns a source repository into a browsable wiki. It builds a retrieval index, generates documentation and Mermaid diagrams, and lets you ask questions about the indexed code. It supports GitHub, GitLab, Bitbucket and local repositories.

This is an independent fork of [AsyncFuncAI/deepwiki-open](https://github.com/AsyncFuncAI/deepwiki-open). Upstream’s README now promotes the separate Grok Wiki download, while its open-source repository continues to receive fixes and ships a Kubernetes chart. This fork focuses on the self-hosted browser app and Docker Compose. It neither downloads nor requires Grok Wiki, and the upstream Helm chart is not included here.

## What this fork adds

- **Native MCP:** The backend serves Streamable HTTP at `/mcp/` without a separate bridge. It supports scoped read/write API keys and retains compatible names for existing repository tools.
- **Documentation collections:** Index external documentation on its own or attach it to a repository. The crawler prefers `llms.txt`, then a sitemap or a bounded HTML crawl. Optional Docling Serve integration handles supported PDFs, office documents and images.
- **Improved Mermaid rendering:** Diagram input is normalized before rendering so common model-generated formatting errors are less likely to break a wiki page.
- **Fork-specific container publishing:** A manually dispatched GitHub Actions workflow checks the image and tests API and UI startup without network access before publishing a Linux amd64 image to GHCR.

See [Native MCP and documentation collections](docs/NATIVE_MCP_AND_COLLECTIONS.md) for configuration, tools and crawler behavior.

## Run locally with Docker

Install Docker with the Compose plugin. Clone this repository and put your chosen model provider and embedding credentials in an untracked `.env` in the project root. For example, the bundled default configuration uses Google for generation and OpenAI for embeddings:

```dotenv
GOOGLE_API_KEY=your_google_api_key
OPENAI_API_KEY=your_openai_api_key
```

Choose a model available to your account and review [API and model configuration](api/README.md) for other providers and settings. For local inference, see the [Ollama guide](Ollama-instruction.md). Then build and run:

```sh
docker compose up -d --build
```

Open [the web UI](http://localhost:3000) and add a repository. The backend health check is [http://localhost:8001/health](http://localhost:8001/health). The standard Compose setup keeps indexed repositories, generated wikis and collections under `~/.adalflow`.

Alternatively, pull an already published Linux amd64 image from the [GitHub Container Registry package](https://github.com/DoubtfulTurnip/deepwiki-open-public/pkgs/container/deepwiki-open-public). Use the version’s full digest for a repeatable deployment. The included Compose file builds from source; if you use the package instead, substitute the image in your own Compose file and keep a persistent mount at `/root/.adalflow`.

## Before exposing it outside your machine

The example Compose file publishes both ports on the Docker host. Keep them on a trusted network, or bind them to loopback and put an authenticated TLS reverse proxy in front. The application’s shared authorization code is not a substitute for that boundary. If MCP is enabled, disable anonymous reads unless you explicitly need them, set the allowed hosts and origins, and give clients the narrowest key they need. Do not commit provider credentials or repository tokens; only give repository tokens read access to the repositories you intend to index. Use a model provider approved to process the code and documentation you index.

## Development

The web app is in `src/` and the Python API in `api/`. Run `npm ci --legacy-peer-deps` and `npm run test:frontend` for the frontend tests. See the [API setup](api/README.md) and [test guide](tests/README.md) for Python dependencies and tests.

Contributions and bug reports for this fork are welcome in this repository. The project retains its upstream [MIT licence](LICENSE).
