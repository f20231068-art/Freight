.PHONY: setup migrate test lint api
setup migrate test lint api:
	python tasks.py $@
