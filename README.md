# DevSwarm

[![CI](https://github.com/bilalhussainx/devswarm/actions/workflows/ci.yml/badge.svg)](https://github.com/bilalhussainx/devswarm/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12-3776ab)

**A parallel AI agent swarm that actually ships software.**

DevSwarm orchestrates multiple AI agents working in parallel to analyze a codebase, plan changes, write code, review quality, run tests, and create pull requests — all visible in a real-time mission-control dashboard.

Connect any GitHub repository, describe a feature, and watch a coordinated swarm of agents build it live.

---

## Architecture

```mermaid
graph TD
    User[User] -->|Feature Request| UI[Next.js Dashboard]
    UI -->|GitHub OAuth| Auth[NextAuth.js + Prisma]
    UI -->|WebSocket| Server[FastAPI + Socket.IO]
    Server -->|Invokes| Graph[LangGraph StateGraph]

    Graph --> Analyze[Analyze Codebase]
    Analyze -->|Local| FS2[FilesystemServer]
    Analyze -->|GitHub| GH[GitHubAPIServer]
    Analyze --> Planner[Planner Agent]
    Planner -->|TaskDAG| Executor[Parallel Executor]

    Executor --> Coder1[Coder Agent 1]
    Executor --> Coder2[Coder Agent 2]
    Executor --> CoderN[Coder Agent N]

    Coder1 --> Review[Reviewer Agent]
    Coder2 --> Review
    CoderN --> Review

    Review -->|Approved| Tester[Tester Agent]
    Review -->|Changes Requested| Executor
    Review -->|Needs Discussion| Human[Human Approval Gate]
    Human -->|Approved| Tester

    Tester -->|Passing| Integrator[Integrator]
    Tester -->|Failing| Executor
    Integrator -->|Local| GitOps[Git Commit]
    Integrator -->|GitHub| PR[Pull Request]

    subgraph Tool Servers
        FS[FilesystemServer]
        Term[TerminalServer]
        Git[GitServer]
        GHAPI[GitHubAPIServer]
    end

    Coder1 --> FS
    Coder1 --> Term
    Coder1 --> GHAPI
    Tester --> Term
    Integrator --> Git
    Integrator --> GHAPI

    Server -->|swarm_event stream| UI
    UI -->|Real-Time| Dashboard[DAG + Reasoning + Diffs]

    subgraph Infrastructure
        PG[(PostgreSQL)]
        RD[(Redis)]
        LLM[LLM Provider]
    end

    Server --> PG
    Server --> RD
    Planner --> LLM
    Coder1 --> LLM

    style Planner fill:#7c3aed,color:#fff
    style Coder1 fill:#6366f1,color:#fff
    style Coder2 fill:#6366f1,color:#fff
    style CoderN fill:#6366f1,color:#fff
    style Review fill:#f59e0b,color:#000
    style Tester fill:#10b981,color:#fff
    style Integrator fill:#06b6d4,color:#fff
    style Human fill:#ef4444,color:#fff
    style PR fill:#06b6d4,color:#fff
    style GH fill:#333,color:#fff
    style PG fill:#336791,color:#fff
    style RD fill:#dc382d,color:#fff
```

### LangGraph State Machine

```
analyze_codebase → create_plan → execute_tasks ⟲ → review_changes
                                                        ├→ run_tests → integrate → END
                                                        ├→ wait_for_human → run_tests
                                                        └→ execute_tasks (fix cycle)
```

Each node reads/writes a shared `SwarmState` (TypedDict with `Annotated[list, add]` reducers). Conditional edges route based on review verdicts, test results, and retry budgets.

---

<img width="1906" height="1036" alt="devswarm2" src="https://github.com/user-attachments/assets/0c84ca11-df7b-4105-a2c5-367b9955f95d" />


<img width="1900" height="1027" alt="devswarm1" src="https://github.com/user-attachments/assets/9c3f4c33-c2ca-4d94-9169-b51a65e6d7a1" />




## Features

### GitHub Integration (Dual Mode)
Connect any GitHub repository through OAuth. DevSwarm creates a feature branch, writes code via the GitHub Contents API (each write auto-commits), and opens a pull request when done. Also works locally with `GitPython` for repos on disk.

### Parallel Agent Execution
The Planner decomposes features into a dependency-aware DAG and identifies which subtasks can run in parallel. The executor spawns concurrent coder agents for maximum throughput.

### Real-Time Observable Execution
Every agent thought, tool call, and result streams live to the dashboard via Socket.IO. Watch agents reason about code, read files, write implementations, and run tests in real-time.

### Human-in-the-Loop Safety Gates
When the Reviewer encounters something that needs human judgment, the swarm pauses and presents a modal dialog. Approve to continue, reject to stop, or provide additional instructions.

### Failure Recovery & Automatic Replanning
Failed tasks and test failures trigger automatic retries with updated context (up to 2 replan cycles). Malformed LLM JSON output is automatically repaired via bracket repair and extraction.

### Text-to-Tool Fallback
When an LLM produces code changes as plain text instead of tool calls, DevSwarm extracts file writes from the output and executes them — ensuring the swarm succeeds even with small local models.

### Live DAG Visualization
ReactFlow-powered directed acyclic graph shows all subtasks as color-coded nodes with animated dependency edges. Nodes transition from pending → running → completed in real-time.

### Smart Context Budgeting
Reads files from the target repo with a priority system (CSS/TSX/JSX first) and a configurable character budget, so even large repos work with smaller LLMs.

---

## Quick Start

### Prerequisites
- Node.js 18+
- Python 3.11+
- Docker (for PostgreSQL + Redis)
- A GitHub account (for OAuth)
- An LLM provider: Anthropic API key **or** Ollama running locally

### 1. Clone & Configure

```bash
git clone https://github.com/bilalhussainx/devswarm.git
cd devswarm
cp .env.example .env
```

Edit `.env`:
```env
# LLM — choose one
LLM_PROVIDER=ollama              # or "claude"
ANTHROPIC_API_KEY=sk-...         # if using claude
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=qwen2.5-coder:7b   # recommended local model

# Database
DATABASE_URL_ASYNC=postgresql+asyncpg://devswarm:devswarm_local@localhost:5432/devswarm

# GitHub OAuth (create at github.com/settings/developers)
GITHUB_CLIENT_ID=...
GITHUB_CLIENT_SECRET=...
NEXTAUTH_SECRET=...
```

### 2. Start Infrastructure

```bash
docker compose up -d   # PostgreSQL 16 + Redis 7
```

### 3. Install Dependencies

```bash
# Frontend
cd apps/web && npm install && npx prisma generate && npx prisma db push && cd ../..

# Backend
cd apps/orchestrator
python -m venv .venv
.venv\Scripts\activate       # Linux/Mac: source .venv/bin/activate
pip install -r requirements.txt
cd ../..

# Root
npm install
```

### 4. Run

```bash
# Start both servers (Turborepo)
npm run dev

# Or separately:
npm run dev:web      # http://localhost:3000
npm run dev:server   # http://localhost:8000
```

### 5. Connect a Repository
1. Open **http://localhost:3000** and sign in with GitHub
2. Click **Add Repository** and connect a GitHub repo
3. Navigate to the repo workspace
4. Type a feature request and watch the swarm work

---

## Tests

The orchestrator and the dashboard are tested separately, and neither needs an API key, database or Redis server.

| Area | What is tested | Tests |
| --- | --- | --- |
| Graph routing | Every branch of the LangGraph edges (plan, execute, review verdicts, test retries, human approval) and that the graph compiles | 24 |
| Planner and reviewer agents | Real agents run end to end against a scripted fake LLM | 6 |
| LLM output parsing | JSON extraction and repair, file-path detection, path safety | 18 |
| Plan building | Invalid agent types, unknown or missing task IDs, dependency-safe scheduling, cycles | 10 |
| RAG chunking | Function boundaries, line ranges, small files, short functions, size cap | 10 |
| Task queue | Per-repo locks, rate limiting and state, against an in-memory Redis | 6 |
| Models | Pydantic validation and JSON round trips | 5 |
| Dashboard stores | Event handling, DAG status updates, tool calls, approvals, stream trimming (Zustand) | 23 |

```bash
# Orchestrator
cd apps/orchestrator
pip install -r requirements-test.txt
ruff check . && pytest --cov

# Dashboard
npm ci
cd apps/web && npx prisma generate
npm run typecheck && npm test
```

CI runs both suites on every push and pull request: the orchestrator on Python 3.11 and 3.12, and the dashboard with lint, typecheck, tests and a production build.

## How It Works

```
1. User submits feature request via dashboard
2. Socket.IO emits "start_swarm" with repo context (local or GitHub)
3. Backend invokes LangGraph StateGraph
4. analyze_codebase reads repo files (filesystem or GitHub API)
   └→ Creates a feature branch in GitHub mode
5. Planner agent decomposes request into a TaskDAG
6. Executor spawns parallel Coder agents
   └→ Each write_file auto-commits in GitHub mode
7. Reviewer agent approves or requests changes
8. Tester agent validates (auto-retry on failure)
9. Integrator creates a PR (GitHub) or commits (local)
10. All events stream to frontend in real-time
```

---

## Tech Stack

| Layer | Technology |
|---|---|
| **Frontend** | Next.js 14, TypeScript, Tailwind CSS, Zustand |
| **Auth** | NextAuth.js, GitHub OAuth, Prisma adapter |
| **Visualization** | ReactFlow (DAG), react-diff-viewer, Framer Motion |
| **UI** | Radix UI (Dialog, Tabs), Lucide React |
| **Backend** | FastAPI, Python 3.11+, python-socketio |
| **AI Orchestration** | LangGraph (StateGraph), LangChain |
| **LLM Providers** | Anthropic Claude, Ollama (local models) |
| **Database** | PostgreSQL 16, SQLAlchemy (async), Prisma |
| **Cache / Queue** | Redis 7 |
| **Git** | GitPython (local), GitHub REST API (remote) |
| **Monorepo** | Turborepo |
| **Infrastructure** | Docker Compose |

---

## Project Structure

```
devswarm/
├── apps/
│   ├── web/                        # Next.js 14 frontend
│   │   └── src/
│   │       ├── app/                # App Router pages
│   │       │   ├── api/auth/       # NextAuth.js endpoints
│   │       │   ├── api/github/     # GitHub integration routes
│   │       │   ├── dashboard/      # Main dashboard page
│   │       │   └── workspace/      # [repoId] workspace page
│   │       ├── components/
│   │       │   └── dashboard/      # 15+ dashboard components
│   │       │       ├── SwarmDashboard.tsx
│   │       │       ├── DAGVisualizer.tsx
│   │       │       ├── AgentReasoningStream.tsx
│   │       │       ├── ToolCallLog.tsx
│   │       │       ├── CodeDiffViewer.tsx
│   │       │       ├── HumanApprovalModal.tsx
│   │       │       └── ...
│   │       ├── hooks/              # useSwarmSocket
│   │       ├── stores/             # Zustand (swarmStore, daemonStore)
│   │       └── lib/                # Types, API client, auth
│   │
│   └── orchestrator/               # Python FastAPI backend
│       ├── agents/                 # Agent implementations
│       │   ├── base_agent.py       # Base: LLM loop, tools, JSON repair
│       │   ├── planner.py          # Decomposes features → TaskDAG
│       │   ├── coder.py            # Implements code changes
│       │   ├── reviewer.py         # Reviews code quality
│       │   ├── tester.py           # Runs test suites
│       │   └── integrator.py       # Commits / creates PRs
│       ├── graph/                  # LangGraph orchestration
│       │   ├── swarm_graph.py      # StateGraph definition
│       │   ├── state.py            # SwarmState TypedDict
│       │   ├── nodes.py            # 7 execution nodes
│       │   └── edges.py            # Conditional routing
│       ├── mcp/                    # Tool servers
│       │   ├── filesystem_server.py
│       │   ├── terminal_server.py
│       │   ├── git_server.py
│       │   └── github_api_server.py
│       ├── tools/                  # LangChain tool wrappers
│       ├── models/                 # Pydantic models (AgentEvent, TaskDAG)
│       ├── db/                     # PostgreSQL (SQLAlchemy async)
│       ├── session/                # SwarmSessionContext
│       ├── daemon/                 # GitHub polling daemon
│       ├── llm/                    # LLM provider factory
│       ├── rag/                    # ChromaDB vector search
│       ├── utils/                  # EventEmitter, streaming
│       └── main.py                 # FastAPI + Socket.IO entry point
│
├── demo-repo/                      # Sample React app for local testing
├── docker-compose.yml              # PostgreSQL + Redis
├── turbo.json                      # Turborepo config
└── package.json                    # Monorepo root
```

---

## Agent Architecture

All agents inherit from `BaseAgent`, which provides:

- **Agentic tool loop** — iterates LLM → tool calls → results until a final text response
- **Text-to-tool fallback** — extracts file writes from plain text when LLM skips tool calls
- **Event emission** — every tool call emits `agent_tool_call` / `agent_tool_result` events to the frontend
- **JSON repair** — fixes trailing commas, single quotes, and extracts from fenced blocks
- **LLM retry** — exponential backoff (3 attempts) on transient API errors
- **Safe execution** — `run()` catches all exceptions and returns structured error dicts

### Tool Servers

| Server | Capabilities |
|---|---|
| **FilesystemServer** | Read/write files, directory listing, regex search. Path-validated against target repo. |
| **TerminalServer** | Whitelisted command execution (npm, git, python). Blocks dangerous commands. |
| **GitServer** | Branch creation, staging, commits, diffs, log via GitPython. |
| **GitHubAPIServer** | Read/write files (auto-commit), branch creation, PR creation via GitHub REST API. |

Tools are context-aware: the factory in `tools/__init__.py` returns local or GitHub-backed tools based on the session's `mode` field.

---

## Real-Time Communication

A single `"swarm_event"` Socket.IO channel carries all `AgentEvent` messages from backend to frontend. The Zustand store routes each event type to update the appropriate UI slice:

| Event Type | UI Update |
|---|---|
| `planning_started/completed` | DAG visualization |
| `agent_started/completed` | Agent reasoning stream |
| `agent_tool_call/result` | Tool call log |
| `code_change` | Code diff viewer |
| `human_approval_requested` | Approval modal |
| `swarm_completed/failed` | Completion card |

---

Built with Claude by Anthropic.

## Author

Bilal Hussain, full-stack and AI engineer, Toronto. [bilalhussain.dev](https://bilalhussain.dev) | [Upwork](https://www.upwork.com/freelancers/~014bd51899f5fff4db)
