#!/usr/bin/env bash
# From the dataset to the page: load the tables, calculate everything and show the page on this computer.
set -eu
cd "$(dirname "$0")/.."
uv run --extra fastest python -m lap3d.build
cd web
npm ci
npm run build
npx vite preview
