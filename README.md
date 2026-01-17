# Zero-Cost RAG Monorepo

## Overview
This repository is a monorepo for the Zero-Cost RAG (Retrieval-Augmented Generation) project, containing both the backend and frontend codebases. It is designed to simplify development, dependency management, and deployment by grouping related projects in a single repository.

## Original Repositories & Detailed Working

For the most up-to-date code, detailed documentation, and individual project instructions, please refer to the original repositories:

- **Backend:** [https://github.com/SRG-21/document-management-rag-backend.git](https://github.com/SRG-21/document-management-rag-backend.git)
- **Frontend:** [https://github.com/SRG-21/document-management-rag-frontend.git](https://github.com/SRG-21/document-management-rag-frontend.git)

> Note: The monorepo may not always have the latest updates from these repositories. Always check the original repos for the most current code and documentation.

## Structure

```
monorepo/
	backend/    # Backend service (imported as a git subtree)
	frontend/   # Frontend app (imported as a git subtree)
	README.md   # Project documentation
```

## How It Works

- The backend and frontend directories are managed as git subtrees, preserving their commit histories.
- Updates to the original backend or frontend repositories are not automatically reflected here. To sync changes, use:
	- `git subtree add --prefix=backend backend main`
	- `git subtree add --prefix=frontend frontend main`
- You can push changes from this monorepo to GitHub as a single repository, making collaboration and CI/CD easier.

## Getting Started

1. Clone this repository:
	```bash
	git clone https://github.com/SRG-21/resume-diff-ai-monorepo
	cd zero-cost-rag-monorepo
	```
2. Install dependencies for each project as needed (e.g., using npm, pnpm, or yarn).
3. Follow the backend and frontend README files for service-specific setup and usage.

## Keeping Subtrees Updated

To pull the latest changes from the original backend or frontend repositories:

```bash
git subtree pull --prefix=backend backend main
git subtree pull --prefix=frontend frontend main
```

## License

See individual project folders for license details.
