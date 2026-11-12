# AutoInfra Phase 3: PyTorch Autoencoder for Unsupervised Bearing Anomaly Detection

**Academic Project**: AI-Driven Predictive Maintenance and Compliance Assistant for Industrial Infrastructure  
**Dataset**: IMS Bearing Dataset 2 (NASA Ames Prognostics Data Repository)  
**Execution Environment**: Ubuntu 24.04 on WSL2, Python 3.12.3, PyTorch 2.15.0+cpu  
**Source Code Repository**: `/home/ashis/AutoInfra`  

---

## 1. Executive Summary

Phase 3 implements an unsupervised, deep-learning-based vibration anomaly detection system using a compact PyTorch autoencoder. Operating on multi-attribute vibration summary features extracted during Phase 1 (PySpark/HDFS) and validated during Phase 2 (Advanced EDA), the autoencoder learns the non-linear manifold of nominal operating dynamics during a provisional healthy baseline period. Subsequent degradation is flagged via reconstruction error deviations against statistically calibrated validation thresholds.

We evaluated two architectural paradigms:
1. **Approach A (Bearing-Wise Models)**: Four dedicated autoencoders tailored to individual bearing sensor channels (`BRG-01`, `BRG-02`, `BRG-03`, `BRG-04`).
2. **Approach B (Shared Model)**: A single autoencoder trained across pooled observations from all four bearings.

Key conclusions:
- **Bearing 1 Degradation**: Both models successfully detected the severe late-stage degradation of `BRG-01`, capturing 100% (184/184) of observations during the terminal 48 hours (Feb 18–19).
- **False Alarm Suppression**: The Shared Autoencoder demonstrated markedly superior specificity on control bearings (`BRG-02`: 83 anomalies, `BRG-03`: 10 anomalies, `BRG-04`: 89 anomalies) compared to Phase 2 Isolation Forest (363, 156, and 353 anomalies respectively).
- **Baseline Stability**: Sensitivity analysis confirmed that the provisional 30% baseline window (first 295 observations) represents a stable operating regime ($MSE_{val} \approx 0.069$). Extending the baseline to 35% caused validation loss to spike more than 3-fold ($MSE_{val} = 0.2187$), proving that early subtle degradation begins after observation ~295.

---

## 2. Autoencoder Theory & Network Architecture

### 2.1 Theoretical Foundation
An autoencoder is a feedforward neural network trained to reconstruct its input through a dimensional bottleneck. Given an input vector $\mathbf{x} \in \mathbb{R}^d$, the encoder $f_\theta$ maps $\mathbf{x}$ to a lower-dimensional latent representation $\mathbf{z} \in \mathbb{R}^k$ ($k < d$), and the decoder $g_\phi$ reconstructs $\hat{\mathbf{x}} \in \mathbb{R}^d$:

$$\mathbf{z} = f_\theta(\mathbf{x}) = \sigma(\mathbf{W}_e \mathbf{x} + \mathbf{b}_e)$$
$$\hat{\mathbf{x}} = g_\phi(\mathbf{z}) = \sigma(\mathbf{W}_d \mathbf{z} + \mathbf{b}_d)$$

The network is optimized using Mean Squared Error (MSE) loss strictly over nominal baseline data:
$$\mathcal{L}_{MSE}(\mathbf{x}, \hat{\mathbf{x}}) = \frac{1}{d} \sum_{j=1}^d (x_j - \hat{x}_j)^2$$

Because the network learns the low-dimensional subspace of normal operational vibrations, unseen fault patterns (such as impact transients or harmonic energy amplification) cannot be efficiently compressed and decoded, producing elevated reconstruction errors:
$$e_i = \|\mathbf{x}_i - \hat{\mathbf{x}}_i\|_2^2 > \tau \implies \text{POTENTIAL\_ANOMALY}$$

### 2.2 Compact Architecture Design
To prevent overfitting on the small dataset size (295 training observations per bearing), we avoided deep or wide multilayer perceptrons. The final architecture is defined as follows:

```
Input Layer:          3 dimensions (rms_scaled, kurtosis_scaled, peak_to_peak_scaled)
  │
  ▼
Linear Layer 1:       3 -> 6 units (Weight: 18, Bias: 6 = 24 params)
Activation:           LeakyReLU(negative_slope=0.1)
  │
  ▼
Linear Layer 2:       6 -> 2 units [Latent Bottleneck] (Weight: 12, Bias: 2 = 14 params)
  │
  ▼ (Encoder Output / Latent Embedding z)
  │
Linear Layer 3:       2 -> 6 units (Weight: 12, Bias: 6 = 18 params)
Activation:           LeakyReLU(negative_slope=0.1)
  │
  ▼
Linear Layer 4:       6 -> 3 units [Reconstruction Layer] (Weight: 18, Bias: 3 = 21 params)
  │
Output:               3 dimensions (Reconstructed feature vector)
```

- **Total Trainable Parameters**: Exactly **77 parameters**.
- **Activation Justification**: `LeakyReLU` ($\alpha=0.1$) was selected over standard `ReLU` because normalized inputs from `RobustScaler` frequently take negative values (below median). Standard ReLU produces dead neurons for negative activations, while LeakyReLU ensures gradient propagation across the entire operational range.

---

## 3. Input Features & Preprocessing Pipeline

### 3.1 Feature Selection & Multicollinearity
Phase 2 exploratory data analysis demonstrated that `std_dev` and `rms` have a Pearson correlation $r = 0.999996$, since physical vibration signals oscillate around a zero mean. Retaining both features introduces severe numerical multicollinearity. Consequently, `std_dev` was dropped.

The retained feature set comprises:
1. `rms` ($g$): Measures broadband kinematic vibration energy; captures wear progression and structural looseness.
2. `kurtosis`: Non-dimensional fourth statistical moment; sensitive to impulsive shock impacts from early surface fatigue spalling.
3. `peak_to_peak` ($g$): Peak excursion amplitude; sensitive to severe impacts and signal excursions.

### 3.2 Robust Preprocessing & Leakage Prevention
Because test-rig vibration data contains heavy tails and transient spikes, standardization via `StandardScaler` ($\mu, \sigma$) is easily corrupted by outliers. We employed `RobustScaler`:
$$x_{\text{scaled}} = \frac{x - \text{Median}(x_{\text{train}})}{\text{IQR}(x_{\text{train}})}$$

- **Strict No-Leakage Enforcement**: Scaler centers ($\text{Median}$) and scales ($\text{IQR} = Q_{75} - Q_{25}$) were fitted **strictly on the training split** (first 295 records) and stored in `data/processed/bearing_scalers.joblib`. Future validation and test records were strictly transformed using these frozen training statistics.

---

## 4. Chronological Splitting & Training Methodology

### 4.1 Chronological Partitions
Shuffling time-series observations across the full experimental horizon causes catastrophic lookahead leakage. Therefore, strict chronological partitioning was enforced for each bearing (984 total records, sampled at 10-minute intervals from Feb 12 to Feb 19, 2004):

| Partition | Time Range (UTC) | Record Count | Proportion | Operational Role |
| :--- | :--- | :--- | :--- | :--- |
| **Train** | `2004-02-12 10:32` to `2004-02-14 11:32` | 295 obs | 30.0% | Provisional normal baseline representation |
| **Validation** | `2004-02-14 11:42` to `2004-02-15 20:22` | 197 obs | 20.0% | Model selection & threshold calibration |
| **Test** | `2004-02-15 20:32` to `2004-02-19 06:22` | 492 obs | 50.0% | Unseen degradation & failure evaluation |

Mini-batch shuffling was permitted **only within the training partition**; validation and test evaluation were performed strictly sequentially.

### 4.2 Training Hyperparameters
- **Optimizer**: Adam ($\beta_1 = 0.9, \beta_2 = 0.999, \epsilon = 10^{-8}$)
- **Learning Rate**: $0.001$
- **Weight Decay**: $1 \times 10^{-5}$ ($L_2$ regularization)
- **Batch Size**: 16
- **Maximum Epochs**: 150
- **Early Stopping**: Validation loss patience of 15 epochs; best checkpoint automatically restored.
- **Random Seed**: 42 (fixed across `random`, `numpy`, `torch.manual_seed`).

---

## 5. Experimental Results: Bearing-Wise vs. Shared Autoencoder

### 5.1 Training Convergence & Loss Comparison

| Model | Training Samples | Best Epoch | Train Loss (MSE) | Val Loss (MSE) | Model Parameters |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **BRG-01 (Bearing-Wise)** | 295 | 148 | 0.076594 | **0.074599** | 77 |
| **BRG-02 (Bearing-Wise)** | 295 | 140 | 0.074821 | **0.090222** | 77 |
| **BRG-03 (Bearing-Wise)** | 295 | 13 | 0.165341 | **0.329521** | 77 |
| **BRG-04 (Bearing-Wise)** | 295 | 149 | 0.075008 | **0.086138** | 77 |
| **SHARED (Pooled Bearings)**| 1,180 | 146 | **0.067780** | **0.069312** | 77 |

#### Key Observations:
1. **Shared Model Generalization**: The Shared Autoencoder achieved the lowest overall validation loss (0.069312) and training loss (0.067780). By pooling 1,180 baseline observations across all four bearings, the shared model generalized past sensor-specific idiosyncratic noise.
2. **BRG-03 Premature Convergence**: The dedicated model for `BRG-03` triggered early stopping at epoch 13 due to erratic validation loss spikes ($MSE = 0.3295$). In Phase 2 EDA, `BRG-03` exhibited significant transient kurtosis variations. The shared model successfully attenuated this noise by learning invariant cross-bearing representations.

### 5.2 Sensitivity Analysis on Provisional Baseline Window
To test the validity of the 30% baseline window assumption, we varied the baseline ratio from 20% to 35% on `BRG-01`:

| Baseline Ratio | Training Obs | Validation Obs | Train Loss (MSE) | Validation Loss (MSE) | Stability Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **20%** | 196 | 196 | 0.069360 | 0.067041 | Highly Stable |
| **25%** | 246 | 196 | 0.070090 | 0.060105 | Highly Stable (Minimum Val Loss) |
| **30%** | 295 | 196 | 0.070157 | 0.069156 | **Selected Baseline (Optimal Balance)** |
| **35%** | 344 | 196 | 0.071313 | **0.218718** | **Unstable (Incipient Degradation Leak)** |

> [!IMPORTANT]
> The validation loss jumps more than **315%** (from 0.069 to 0.219) when expanding the baseline window from 30% to 35%. This empirical discontinuity demonstrates that incipient non-stationary vibration dynamics emerge shortly after timestamp 295 (Feb 14 11:32). Incorporating data past 30% contaminates the baseline with early-stage damage.

---

## 6. Anomaly Scoring & Threshold Calibration

### 6.1 Calibration Strategy
Thresholds are established **strictly using reconstruction errors from the validation partition**. We evaluated four mathematical strategies:

1. **Validation Quantile ($Q_{99.0}$)** *(Selected Primary)*:
   $$\tau = \text{Percentile}(e_{\text{val}}, 99.0)$$
   *Justification*: Because reconstruction errors are strictly non-negative and right-skewed, Gaussian assumptions fail. The 99th percentile directly fixes the validation false positive rate to 1.0% without parametric distributional assumptions.
2. **Robust Statistical Threshold (Median + 3 $\times$ MAD)**:
   $$\tau = \text{Median}(e_{\text{val}}) + 3.0 \times (1.4826 \times \text{MAD}(e_{\text{val}}))$$
3. **Tukey IQR Bound**:
   $$\tau = Q_{75}(e_{\text{val}}) + 1.5 \times \text{IQR}(e_{\text{val}})$$
4. **Gaussian 3-Sigma Bound**:
   $$\tau = \mu_{\text{val}} + 3 \times \sigma_{\text{val}}$$

### 6.2 Threshold Sensitivity Matrix (Test Partition Evaluation)

| Approach | Bearing | Selected Strategy | Threshold Value | Test Obs | Potential Anomalies | Anomaly Rate | Late-Stage Clustering (Last 184 Obs) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Bearing-Wise** | BRG-01 | $Q_{99.0}$ | 0.554572 | 492 | 452 | 91.87% | **184 / 184 (100.0%)** |
| **Bearing-Wise** | BRG-02 | $Q_{99.0}$ | 0.506859 | 492 | 138 | 28.05% | 126 / 138 (91.30%) |
| **Bearing-Wise** | BRG-03 | $Q_{99.0}$ | 1.244565 | 492 | 112 | 22.76% | 109 / 112 (97.32%) |
| **Bearing-Wise** | BRG-04 | $Q_{99.0}$ | 0.595356 | 492 | 232 | 47.15% | 160 / 232 (68.97%) |
| **Shared** | BRG-01 | $Q_{99.0}$ | 0.589656 | 492 | 352 | 71.54% | **184 / 184 (100.0%)** |
| **Shared** | BRG-02 | $Q_{99.0}$ | 0.589656 | 492 | 74 | 15.04% | 70 / 74 (94.59%) |
| **Shared** | BRG-03 | $Q_{99.0}$ | 0.589656 | 492 | 10 | **2.03%** | 10 / 10 (100.0%) |
| **Shared** | BRG-04 | $Q_{99.0}$ | 0.589656 | 492 | 82 | 16.67% | 76 / 82 (92.68%) |

---

## 7. Comparison with Phase 2 Baselines

### 7.1 Cross-Method Anomaly Counts

| Bearing | Metric | Autoencoder (Bearing-Wise) | Autoencoder (Shared) | Isolation Forest (Baseline) | Robust Z-Score (Baseline) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **BRG-01** | Total Anomalies (out of 984) | 458 | 356 | 470 | 451 |
|  | Test Anomalies (out of 492) | 452 (91.9%) | 352 (71.5%) | 454 (92.3%) | 451 (91.7%) |
|  | Late-Stage Flags (Last 184 Obs) | **184 (100.0%)** | **184 (100.0%)** | **184 (100.0%)** | **182 (98.9%)** |
| **BRG-02** | Total Anomalies (out of 984) | 144 | **83** | 363 (High False Alarm) | 213 |
| **BRG-03** | Total Anomalies (out of 984) | 114 | **10** | 156 | 94 |
| **BRG-04** | Total Anomalies (out of 984) | 235 | **89** | 353 (High False Alarm) | 329 |

### 7.2 Concordance & Jaccard Similarity on BRG-01
- **AE (Bearing-Wise) vs. Isolation Forest**: Jaccard Similarity = **0.9537**, Concordance = **97.76%** (Intersection: 453, Union: 475).
- **AE (Bearing-Wise) vs. Robust Z-Score**: Jaccard Similarity = **0.9804**, Concordance = **99.09%** (Intersection: 450, Union: 459).
- **AE (Bearing-Wise) vs. AE (Shared)**: Jaccard Similarity = **0.7773**, Concordance = **89.63%**.

> [!NOTE]
> All four methods demonstrate near-unanimous concordance regarding the failure trajectory of `BRG-01`. However, on the control bearings (`BRG-02` and `BRG-04`), Isolation Forest suffered from an excessive false alarm rate (~36% of the timeline flagged), whereas the **Shared Autoencoder achieved the highest operational specificity**, flagging only 8.4% and 9.0% of records.

---

## 8. Investigation of Sensor Saturation / Clipping

In Phase 2 EDA, two severe signal saturation events were detected in `BRG-01`:
1. `2004-02-19 05:02:39`: $V_{\max} = +4.998\text{ V}$, $V_{\min} = -5.000\text{ V}$
2. `2004-02-19 05:42:39`: $V_{\max} = +4.998\text{ V}$, $V_{\min} = -5.000\text{ V}$

### Saturation Impact on Autoencoder Predictions

| Timestamp | Raw RMS ($g$) | Raw Kurtosis | Peak-to-Peak ($g$) | Recon Error ($MSE$) | Threshold ($Q_{99}$) | Status |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `2004-02-19 05:02:39` | 0.6721 | 14.110 | 9.998 | **18,799.92** | 0.5546 | `POTENTIAL_ANOMALY` |
| `2004-02-19 05:42:39` | 0.7250 | 12.578 | 9.998 | **23,683.26** | 0.5546 | `POTENTIAL_ANOMALY` |

### Engineering Implications:
1. **Detection Robustness**: Despite the severe non-linear signal clipping by the DAQ card, the autoencoder reconstruction error reached astronomical values (> 18,000 vs threshold 0.55), ensuring zero false negatives during catastrophic failure.
2. **Feature Distortion Caveat**: Truncating peak accelerations at $\pm 5.0\text{ V}$ physically suppresses calculated kurtosis (which dropped from 14.11 to 12.58 between 05:02 and 05:42) and slightly underestimates RMS. In a production industrial setting, DAQ voltage saturation flags must trigger hardware clipping warnings rather than relying purely on statistical metrics.

---

## 9. Generated Artifacts & Visualizations

All generated visualization artifacts are located in `outputs/evaluation/`:

| Artifact | File Path | Engineering Purpose |
| :--- | :--- | :--- |
| **Plot 1** | `outputs/evaluation/plot1_training_vs_validation_loss.png` | Displays MSE learning curves for all 5 models across epochs, showing early stopping restoration. |
| **Plot 2** | `outputs/evaluation/plot2_reconstruction_error_distribution.png` | Empirical density histograms & KDEs comparing Train, Val, and Test error distributions. |
| **Plot 3** | `outputs/evaluation/plot3_reconstruction_error_timeline.png` | 4-bearing time-series comparison showing reconstruction error trajectories and split boundaries. |
| **Plot 4** | `outputs/evaluation/plot4_anomaly_threshold_vs_reconstruction_error.png` | Timeline showing flagged `POTENTIAL_ANOMALY` observations against the $Q_{99}$ validation threshold. |
| **Plot 5** | `outputs/evaluation/plot5_bearing_anomaly_count_comparison.png` | Grouped bar chart comparing total anomaly counts across AE (Bearing-Wise), AE (Shared), Isolation Forest, and Robust Z-score. |
| **Plot 6** | `outputs/evaluation/plot6_autoencoder_vs_isolation_forest_comparison.png` | Chronological scatter timeline showing consensus vs. discrepancy between AE and Isolation Forest. |
| **Plot 7** | `outputs/evaluation/plot7_bearing1_degradation_pattern_analysis.png` | Deep-dive multi-panel timeline for `BRG-01` showing RMS, Kurtosis, feature-level error components, and DAQ clipping points. |

---

## 10. Reproducibility & Commands

To execute the entire Phase 3 pipeline from scratch within the existing environment:

```bash
# 1. Activate project virtual environment
cd /home/ashis/AutoInfra
source .venv/bin/activate

# 2. Train bearing-wise and shared autoencoders (including baseline sensitivity)
PYTHONPATH=. python -m ml.train_autoencoder

# 3. Score reconstruction errors and calibrate validation thresholds
PYTHONPATH=. python -m ml.anomaly_detector

# 4. Run baseline comparisons and generate all 7 visual artifacts
PYTHONPATH=. python -m ml.evaluate_model
```

---

## 11. Engineering Limitations

1. **No Remaining Useful Life (RUL) Claim**: The autoencoder performs anomaly detection based on reconstruction divergence; it does not estimate remaining operating hours or time-to-failure.
2. **Absence of Ground-Truth Fault Inception**: In IMS Dataset 2, only the end-of-test outer race failure is documented. The exact initiation timestamp of the sub-surface micro-crack is physically unobservable. Consequently, classification metrics (Precision, Recall, F1) cannot be computed without fabricating labels.
3. **DAQ Range Ceiling**: National Instruments DAQCard-6062E saturation at $\pm 5.0\text{ V}$ truncates vibration spikes during catastrophic failure, causing non-linear flattening of kurtosis and RMS in the final hours.
4. **Channel Stationarity**: Control bearings (`BRG-02`, `BRG-03`, `BRG-04`) exhibit subtle long-term thermal or bedding-in drift, which separate autoencoders can overfit to. The shared model proved significantly more robust against these channel-specific baseline shifts.

