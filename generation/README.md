# Data Generation

This directory contains notebooks and seeds for generating the datasets.

The phases of generating synthetic home data are:

- Generate a description of a Home ([notebook](homes.ipynb))
- Generate the Areas of the Home useful for automation ([notebook](areas.ipynb))
- Generate the devices in each area ([notebook](devices.ipynb))

There is a notebook for each phase, as well as seed data that is used for the
n-shot examples at that phase. The notebooks help drive feeding data from the
previous phase into the next phase. This flow makes it straight forward to
iterate and checkpoint at any particular phase.

The data is generated in a format that can be consumed by https://github.com/allenporter/home-assistant-synthetic-home

### Notebook Development environment

This is an example of how to prepare the python venv for use with the Jupyter notebooks:

1. Create the virtual environment

   ```bash
   $ uv venv
   $ source .venv/bin/activate
   $ uv pip install -r requirements_dev.txt
   ```

1. Open the notebook and select the venv interpreter and kernel
