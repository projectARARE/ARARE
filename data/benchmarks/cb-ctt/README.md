# Revisiting Local Search for Curriculum-Based Course Timetabling

This repository contains the C++ implementation and benchmark instances used in the computational study **“Revisiting Local Search for Curriculum-Based Course Timetabling”**.

The solver addresses the **Curriculum-Based Course Timetabling problem (CB-CTT)** under the ITC 2007 formulation, commonly denoted **UD2**. 

## Repository structure

```text
.
├── instances/   Benchmark instances used in the experiments
├── src/         C++ sources and Makefile
├── LICENSE.txt  License terms
└── README.md
```

Best-known solutions and additional benchmark information are available on [OptHub](https://opthub.uniud.it/problems/timetabling/edutt/ctt/cb-ctt-ud2).

## Requirements

The implementation depends on:

- a recent GNU C++ compiler;
- [EasyLocal++ 3](https://bitbucket.org/satt/easylocal-3/src/no_output/);
- Boost.Program_options;
- GNU Make;

The experiments reported in the paper were performed on Ubuntu 24.04 with GNU C++ 13.3.

On Debian or Ubuntu, install the compiler, Make, and Boost.Program_options with:

```bash
sudo apt update
sudo apt install build-essential libboost-program-options-dev
```

## Obtaining EasyLocal++

Clone EasyLocal++ separately, for example:

```bash
git clone https://bitbucket.org/satt/easylocal-3.git
```

Then edit the `EASYLOCAL` variable at the beginning of `src/Makefile` so that it points to the EasyLocal++ root directory. 

For further installation details, refer to the [EasyLocal++ repository](https://bitbucket.org/satt/easylocal-3/src/no_output/).

## Building

From the repository root, run:

```bash
cd src
make
```

The Makefile compiles the following source files:

```text
CTT_Data.cc
CTT_Helpers.cc
CTT_Main.cc
```

and creates the executable:

```text
src/ctt.exe
```

To remove the executable and object files, run:

```bash
make clean
```

The default build enables the `ENHANCED` compile-time configuration through `-DENHANCED` in the Makefile. In this configuration, the final screened neighborhood design is used: the violation-driven capacity bias is disabled and moves are restricted to rooms of adequate size whenever possible. Consequently, the command-line options `capacity_bias` and `adequate_room_bias` are parsed for compatibility but do not affect the enhanced build.

## Running the solver

Commands in the examples below assume that the current directory is `src/`.

An input instance is always required:

```bash
./ctt.exe \
  --main::instance ../instances/comp/comp01.ectt \
  --main::method BHC-KSA \
  --main::seed 0
```

The driver provides two solution methods:

- `BHC-KSA`: Hill Climbing initialization followed by iteration-based Simulated Annealing;
- `BHC-KSAtb`: Hill Climbing initialization followed by time-based Simulated Annealing.

When `--main::method` is omitted, the program starts the EasyLocal++ interactive tester. The input instance must still be specified.

### Reproducing the tuned configuration

The following command uses the final parameter configuration reported in the paper and a limit of 200 million solution evaluations:

```bash
./ctt.exe \
  --main::instance ../instances/comp/comp01.ectt \
  --main::method BHC-KSA \
  --main::seed 0 \
  --main::mwd_bias 0.202 \
  --main::critical_course_bias 0.122 \
  --main::critical_course_threshold 3 \
  --main::stability_bias 0.146 \
  --main::swap_bias 0.803 \
  --KSA::start_temperature 5.394 \
  --KSA::min_temperature 0.069 \
  --KSA::cooling_rate 0.988 \
  --KSA::neighbors_accepted_ratio 0.133 \
  --KSA::max_evaluations 200000000
```

For reproducible stochastic experiments, always set `--main::seed` explicitly.

### Competition-calibrated time limit

The experiments in the paper follow the original ITC 2007 time-limit protocol. On the reference platform, the calibrated limit is 192 seconds. For `BHC-KSA`, the `virtual_timeout` option maps this value to a precomputed instance-specific number of iterations:

```bash
./ctt.exe \
  --main::instance ../instances/Erlangen/erlangen2014_1.ectt \
  --main::method BHC-KSA \
  --main::virtual_timeout 192 \
  --main::mwd_bias 0.165 \
  --main::critical_course_bias 0.026 \
  --main::critical_course_threshold 3 \
  --main::stability_bias 0.105 \
  --main::swap_bias 0.274 \
  --KSA::start_temperature 97.622 \
  --KSA::min_temperature 0.090 \
  --KSA::cooling_rate 0.991 \
  --KSA::neighbors_accepted_ratio 0.405
```

The parameter values in this example are specific to the extended-time experiment on the Erlangen dataset and are not the general tuned configuration.

## Main command-line options

| Option | Description |
|---|---|
| `--main::instance <file>` | Input instance; mandatory for every execution |
| `--main::method <name>` | Solution method: `BHC-KSA` or `BHC-KSAtb` |
| `--main::seed <integer>` | Random seed |
| `--main::init_state <file>` | Initial state loaded by the interactive tester |
| `--main::output_file <file>` | Write the final timetable and summary to a file |
| `--main::timeout <seconds>` | Global time budget used by `BHC-KSAtb` |
| `--main::virtual_timeout <seconds>` | Scale a reference timeout to an iteration limit for `BHC-KSA` |
| `--main::irace-enable` ||
| `--main::irace-disable` | Print only the final objective value for irace |

EasyLocal++ runner parameters use their corresponding namespaces, such as `--KSA::start_temperature` and `--KSA::max_evaluations`.

For the time-based method `BHC-KSAtb`, specify the global time budget with `--main::timeout` and the simulated annealing parameters (start_temperature, min_temperature, cooling_rate, neighbors_accepted_ratio) using the `--KSAtb` runner prefix.


## Output

Without `--main::output_file`, the solver writes the final timetable and a summary to standard output:

```text
Cost: <objective value>
Violations: <hard-constraint violations>
Time: <seconds>
```

To save the timetable and summary to a file, use:

```bash
--main::output_file <OUTPUT_FILE>
```

When this option is enabled, a semicolon-separated experimental summary is also printed to standard output.

## Problem references

CB-CTT was introduced by Di Gaspero and Schaerf in [“Multi-neighbourhood local search with application to course timetabling”](https://doi.org/10.1007/978-3-540-45157-0_17). A modified formulation was subsequently adopted as Track 3 of the [Second International Timetabling Competition (ITC 2007)](https://doi.org/10.1287/ijoc.1090.0320). The formulation implemented in this repository is the ITC 2007 version, denoted UD2 by [Bonutti et al.](https://doi.org/10.1007/s10479-010-0707-0).

## Citation

When using this software or its accompanying data in academic work, please cite the associated article. 

```bibtex
@article{ceschia2026revisiting,
  title   = {Revisiting Local Search for Curriculum-Based Course Timetabling},
  author  = {Ceschia, Sara and Da Ros, Francesca and Di Gaspero, Luca and Schaerf, Andrea},
  journal = {Computers \& Operations Research},
  year    = {2026},
  volume  = {TBD},
  number  = {TBD},
  pages   = {TBD},
  doi     = {TBD},
  url     = {TBD}
}
```


## License

This repository is licensed under the [Creative Commons Attribution 4.0 International License (CC BY 4.0)](LICENSE.txt). You may share and adapt the material, including for commercial purposes, provided that appropriate credit is given, a link to the license is supplied, and any changes are indicated.

Copyright © 2026 Sara Ceschia, Francesca Da Ros, Luca Di Gaspero, and Andrea Schaerf.
