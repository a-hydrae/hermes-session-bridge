SHELL := /usr/bin/env bash

.PHONY: doctor install check build test plugin-check extension-build docker-build shell-check clean

doctor:
	./scripts/check-requirements.sh

install:
	corepack pnpm install

check: shell-check plugin-check
	corepack pnpm --filter @hermes-session-bridge/shared build
	corepack pnpm --filter @hermes-session-bridge/extension check

build:
	corepack pnpm --filter @hermes-session-bridge/extension build

test:
	python3 -m unittest apps.bridge_api_python.test_api_lifecycle

plugin-check:
	python3 -B -m py_compile \
		apps/bridge_api_python/__init__.py \
		apps/bridge_api_python/app.py \
		apps/bridge_api_python/test_api_lifecycle.py \
		.hermes/plugins/hermes-session-bridge/__init__.py \
		.hermes/plugins/hermes-session-bridge/client.py \
		.hermes/plugins/hermes-session-bridge/tools.py \
		.hermes/plugins/hermes-session-bridge/schemas.py
	python3 scripts/plugin-smoke.py

extension-build:
	corepack pnpm --filter @hermes-session-bridge/extension build

docker-build:
	docker build -f docker/Dockerfile.api-python .

shell-check:
	bash -n scripts/check-requirements.sh
	bash -n scripts/install.sh

clean:
	rm -rf apps/extension/dist packages/shared/dist
