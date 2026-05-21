# Create the folder structure
mkdir -p pipeline tests out

# Create empty Python files
touch pipeline/__init__.py
touch pipeline/cli.py
touch pipeline/ingest.py
touch pipeline/quality.py
touch pipeline/aggregate.py
touch pipeline/billing.py

# Create empty test files
touch tests/__init__.py
touch tests/test_ingest.py
touch tests/test_aggregate.py
touch tests/test_quality.py

# Create other files
touch requirements.txt
touch Makefile
touch README.md