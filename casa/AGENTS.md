# Working on the site compiler

Use the [Mac workflow](../docs/casa/README.md) for this directory. Run `make -f casa/Makefile setup`, then `make -f casa/Makefile check` from the repository root. When changing the native adapter, set `DAWN_ENGINE` to a local Swift package and run `make -f casa/Makefile check-metal`. This target fails if the package is absent. Keep local paths, private scenes, captures and generated kits out of Git.

Keep the integration in `casa/`, `casa-prisma` and `docs/casa/`. The Studio command, original examples and root instructions belong to the upstream project. Follow the [contribution checklist](../docs/casa/contributions.md) before sharing any fix. Always inspect both the diff and the commits.
