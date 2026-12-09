.PHONY: hooks test scan

hooks:   ## switch on the pre-commit secret scan (once per clone)
	git config core.hooksPath .githooks

test:    ## run every test (needs Docker)
	cd tests && python3 -m unittest $(basename $(notdir $(wildcard tests/test_*.py)))
	sh tests/run_lab_tests.sh

scan:    ## scan every tracked file for secrets
	git ls-files -z | xargs -0 python3 tools/secret_scan.py
