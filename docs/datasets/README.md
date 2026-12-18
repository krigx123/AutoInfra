# Bearing datasets used by the generalisation study

AutoInfra's production model is trained on NASA IMS Test 2 only, and that pipeline is unchanged.
The generalisation study (`ml/generalization/`) adds IMS Tests 1 and 3, CWRU and FEMTO/PRONOSTIA.
Each dataset is evaluated separately and none are pooled for training.

Every fact below comes from the named source. Anything a source does not state is marked
**not stated**, and the adapter stores it as `None`.

## Summary

| | IMS Test 1 | IMS Test 2 (baseline) | IMS Test 3 | CWRU | FEMTO / PRONOSTIA |
|---|---|---|---|---|---|
| Kind | run to failure | run to failure | run to failure | seeded faults, short recordings | accelerated run to failure |
| Bearings | 4 × Rexnord ZA-2115 | 4 × Rexnord ZA-2115 | 4 × Rexnord ZA-2115 | SKF 6205-2RS JEM (drive end) | 6 learning-set bearings |
| Speed | 2000 rpm | 2000 rpm | 2000 rpm | 1797 / 1772 / 1750 / 1730 rpm (0–3 hp) | 1800 / 1650 / 1500 rpm |
| Load | 6000 lbf radial | 6000 lbf radial | 6000 lbf radial | 0–3 hp motor load | 4000 / 4200 / 5000 N |
| Sampling rate | 20 kHz | 20 kHz | 20 kHz | 12 kHz (fault files); normal baseline **not stated** | 25.6 kHz |
| Snapshot | 20,480 samples every 10 min (first 43 files: 5 min) | 20,480 every 10 min | 20,480 every 10 min | continuous ≈10 s (fault) / 20–40 s (normal) | 2,560 samples every 10 s |
| Channels used | x-axis per bearing (ch1, 3, 5, 7) | ch1–4 | ch1–4 | drive-end accelerometer (DE) | horizontal |
| Sample unit | **not stated** | **not stated** | **not stated** | **not stated** | g |
| Ground truth | B3 inner race, B4 roller defect (end of test) | B1 outer race (end) | B3 outer race (end) | fault type and diameter for every file | failure (> 20 g), mode not given |
| Labels in this study | proxy | proxy | proxy | **real** | proxy |
| Files used | 2,156 | 984 | 6,324 (readme: 4,448; see below) | 40 (4 normal, 36 fault) | 7,534 |
| Snapshots / windows | 2,156 × 4 bearings | 984 × 4 | 6,324 × 4 | 2,953 (12 kHz assumption) / 2,331 (48 kHz) | 7,534 |

## NASA IMS (Tests 1, 2 and 3)

- **Source:** NASA Prognostics Data Repository, `https://data.nasa.gov/docs/legacy/IMS.zip`
  (1,061,902,801 bytes; SHA-256 `6cb42c26…9ce9ec2`). The archive contains
  "Readme Document for IMS Bearing Data.pdf", which is the source of the facts below.
  The data come from the NSF I/UCR Center for Intelligent Maintenance Systems, with support from
  Rexnord Corp.
- **Reference publication** named in the readme: H. Qiu, J. Lee, J. Lin, "Wavelet filter-based weak
  signature detection method and its application on roller bearing prognostics,"
  *J. Sound Vib.* 289 (2006) 1066–1090.
- **Rig:** four bearings on one shaft at a constant 2000 rpm under a 6000 lbs radial load, with
  forced lubrication. The sensors are PCB 353B33 ICP accelerometers, read by an NI DAQ Card 6062E.
  Test 1 has two accelerometers per bearing (x and y); Tests 2 and 3 have one.
- **Format:** ASCII files named `YYYY.MM.DD.hh.mm.ss`, with one tab-separated column per channel.
- **Failures:** all occurred "after exceeding designed life time" (more than 100 million revolutions).
- **Licence:** the NASA repository lists the data as public. No separate licence file is shipped.
  Cite the reference publication above.
- **Discrepancy in Test 3:** the readme gives 4,448 files from 2004‑03‑04 09:27:46 to 2004‑04‑04
  19:01:57. The archive folder (`4th_test/txt`) holds 6,324 files ending 2004‑04‑18 02:42:55, so
  1,876 files fall after the documented end. The source does not explain the difference. The
  study therefore runs Test 3 twice:
  - `ims_test3`: all 6,324 files;
  - `ims_test3_readme`: only the 4,448 files in the documented period.
- **Limitations:**
  - Labels exist only per bearing, at the end of a test, so every snapshot-level metric is
    computed on proxy labels.
  - There are long pauses between working days.
  - Test 2 has 8 near-zero-signal snapshots and Test 3 has 4. They are excluded from scoring,
    the same rule the production evaluation uses.

## Case Western Reserve University (CWRU) Bearing Data Center

- **Source:** `https://engineering.case.edu/bearingdatacenter`, using the apparatus page, the
  normal-baseline page and the 12k drive-end fault page. The 40 files used, with their URLs and
  SHA-256 checksums, are listed in [`cwru_manifest.csv`](cwru_manifest.csv).
- **Rig:** a 2 hp Reliance motor, with accelerometers at 12 o'clock on the drive-end and fan-end
  housings. Single-point faults of 0.007, 0.014 and 0.021 in were made by electro-discharge
  machining on the inner race (IR), the balls (B) and the outer race (OR). Outer-race files used
  here have the fault at the 6 o'clock ("centred") position.
- **Sampling rate:** "Digital data was collected at 12,000 samples per second, and data was also
  collected at 48,000 samples per second for drive end bearing faults." The normal-baseline page
  does **not** say which rate its files use. The study runs both assumptions:
  - `cwru_normal12k`: normal files read as 12 kHz;
  - `cwru_normal48k`: normal files read as 48 kHz, then decimated by 4 with an order-8 Chebyshev
    anti-alias filter. This is resampling only; no spectral feature is used.
- **Format:** MATLAB v5 files with variables `X<id>_DE_time`, `X<id>_FE_time`, `X<id>_BA_time` and
  `X<id>RPM`. Two quirks:
  - `99.mat` also contains the `X098_*` variables, so the adapter selects variables by file id.
  - Files 98 and 99 have no RPM variable, so their RPM is stored as `None`.
- **Licence:** the pages state no licence or terms of use. The data are publicly downloadable.
  Cite the Bearing Data Center.
- **Limitations:**
  - The faults are artificial, and the recordings are short and stationary. There is no
    degradation over time, so there is no lead time to measure.
  - There is one normal recording per load.
  - The normal baseline's sampling rate is ambiguous (see above).
  - Under the 48 kHz assumption, a validation load has only 29–59 windows, so its Q99 threshold
    is close to the validation maximum.

## FEMTO-ST / PRONOSTIA (IEEE PHM 2012 Data Challenge)

- **Reference:** P. Nectoux, R. Gouriveau, K. Medjaher, E. Ramasso, B. Chebel-Morello, N. Zerhouni,
  C. Varnier, "PRONOSTIA: An experimental platform for bearings accelerated degradation tests,"
  IEEE Int. Conf. on Prognostics and Health Management, Denver, 2012, pp. 1–8.
- **Source of files:** the original FEMTO-ST download page is no longer served. The learning set
  was taken from the GitHub mirror `wkzs111/phm-ieee-2012-data-challenge-dataset`. **The mirror's
  README says the licence is unknown** and asks users to cite the paper above. Because of this, the
  files are not redistributed here and the download script fetches them from the mirror.
- **Test conditions:**
  - condition 1: 1800 rpm, 4000 N;
  - condition 2: 1650 rpm, 4200 N;
  - condition 3: 1500 rpm, 5000 N.
  The learning set has two bearings per condition, each run until the vibration amplitude
  exceeded 20 g.
- **Format:** `acc_NNNNN.csv` files with columns hour, minute, second, µs, horizontal acceleration
  and vertical acceleration. Each file holds 2,560 samples (0.1 s at 25.6 kHz), taken every 10 s.
- **Run lengths:** Bearing1_1 2,803 files (7.8 h), Bearing1_2 871 (2.4 h), Bearing2_1 911 (2.5 h),
  Bearing2_2 797 (2.2 h), Bearing3_1 515 (1.4 h), Bearing3_2 1,637 (4.5 h).
- **Limitations:**
  - No failure mode is given.
  - Degradation is accelerated and short.
  - Only two bearings exist per condition, so each condition gives only two cross-bearing
    evaluations.

## Acquisition

Install the extractor once, then fetch each dataset. All downloads land in the gitignored
`data/raw/`:

```bash
sudo apt-get install -y libarchive-tools
```

```bash
python -m scripts.fetch_datasets --dataset ims
```

```bash
python -m scripts.fetch_datasets --dataset cwru
```

```bash
python -m scripts.fetch_datasets --dataset femto
```

The IMS download is about 1.1 GB and extracts to 7.1 GB. Then build the feature tables (about
1 minute on 4 cores):

```bash
python -m ml.generalization.extract --dataset all
```

The script checks each file:
- **IMS:** the zip is checked against its SHA-256.
- **CWRU:** each file is checked against the manifest.
- **FEMTO:** the file count per bearing is compared with the counts used in this study.

The script skips files it already has, so it is safe to re-run.

Manual alternative, if the automated download is blocked:
- **IMS:** download `IMS.zip` from the NASA Prognostics Data Repository into `data/raw/ims/` and
  unzip it. Inside `data/raw/ims/IMS`, extract `1st_test.rar`, `2nd_test.rar` and `3rd_test.rar`
  (the last one extracts to `4th_test/txt`).
- **CWRU:** save the 40 files listed in `cwru_manifest.csv` as `data/raw/cwru/<id>.mat`, and copy
  the manifest to `data/raw/cwru/manifest.csv`.
- **FEMTO:** place the six `Learning_set/Bearing*` folders under `data/raw/femto/Learning_set/`.

The derived feature tables (`outputs/generalization/features/*.csv.gz`, about 3.3 MB in total)
are committed, so the experiments can be re-run without the raw data.
