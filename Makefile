.PHONY: setup migrate test lint api web demo start
setup migrate test lint api web demo start:
	python tasks.py $@
