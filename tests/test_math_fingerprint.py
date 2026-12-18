"""第一层公式与符号指纹探针单元测试（纯标准库）."""

import pathlib
import sys
import unittest

SCRIPTS_MODULES = pathlib.Path(__file__).resolve().parent.parent / "scripts" / "modules"
if str(SCRIPTS_MODULES) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_MODULES))

from math_fingerprint import analyze_math_fingerprint, evaluate_math_signals  # noqa: E402


SLOP_THEORY_TEXT = """
Abstract
We propose ExactCert, providing formal guarantees for certified reasoning.

1. Introduction
Consider latent variables α, β, γ, δ, ε, θ, λ, μ, π, ρ, σ, τ, φ, ψ, ω across spaces.

2. Formalization
Theorem 1 (Certified Exact Soundness Guarantee).
For any state x and operator L_cert, the bound holds under ρ_err.

Proposition 2 (Principled Collapse Equivalence).
The representation avoids collapse under exact invariance.

Theorem 3 (Auditable Recovery Bound).
The loss L_rec converges strictly.

We define four equations:
x_1 = α + β  (1)
where α denotes the prior weight and β denotes the noise level.
y_1 = γ + δ  (2)
where γ denotes the residual scaling and δ denotes the step threshold.
z_1 = θ + λ  (3)
where θ denotes the latent projection and λ denotes the regularization term.
w_1 = μ + σ  (4)
where μ denotes the mean shift and σ denotes the variance bound.

Later we only mention Eq. (1) in passing.

3. Experiments
We run accuracy evaluation on ToySet-A and ToySet-B with 3 runs. No mathematical notation is reused here.
"""

HUMAN_THEORY_TEXT = """
Abstract
We analyze convergence of hierarchical SGD.

1. Method
Let α be the learning rate and θ be the parameter vector.
We track the update rule:
θ_{t+1} = θ_t - α ∇ F(θ_t)  (1)
This iteration reduces expected loss over epochs.
The gradient variance satisfies:
E[‖∇ F(θ_t)‖^2] ≤ σ^2  (2)
Combining Eq. (1) and Eq. (2) yields Theorem 1.

Theorem 1.
For step size α < 1/L, Eq. (1) and Eq. (2) guarantee sublinear convergence.

2. Experiments
We set learning rate α = 0.01 and measure θ convergence across noise σ ∈ {0.1, 0.5} on CIFAR-10.
"""


class MathFingerprintTests(unittest.TestCase):
    def test_text_mode_slop_triggers_resonance_and_human_stays_clear(self):
        slop_res = analyze_math_fingerprint(raw_text=SLOP_THEORY_TEXT)
        self.assertIn("SIG_ORPHAN_EQS", slop_res["signals"])
        self.assertIn("SIG_BUZZ_THEOREMS", slop_res["signals"])
        self.assertIn("SIG_TEXTBOOK_WHERE", slop_res["signals"])
        self.assertEqual(slop_res["risk_tier"], "HIGH_HINT")
        self.assertTrue(slop_res["recommend_method_grounding"])
        self.assertGreaterEqual(slop_res["eq_orphan_strict_ratio"], 0.65)
        self.assertGreaterEqual(slop_res["thm_title_buzz_ratio"], 0.9)

        hum_res = analyze_math_fingerprint(raw_text=HUMAN_THEORY_TEXT)
        self.assertEqual(hum_res["risk_tier"], "CLEAR")
        self.assertFalse(hum_res["recommend_method_grounding"])
        self.assertEqual(hum_res["named_thm_ratio"], 0.0)

    def test_evaluate_math_signals_joint_ndld_escalation(self):
        one_sig_metrics = {
            "unique_sub_sym_per_1k": 6.5,
            "unique_greek_per_10p": 5.0,
            "complex_sub_per_1k": 2.0,
            "n_eq_detected": 6,
            "eq_orphan_strict_ratio": 0.30,
            "core_decl_count": 2,
            "named_thm_ratio": 0.50,
            "thm_title_buzz_ratio": 0.0,
            "eq_where_grounded_ratio": 0.20,
            "math_symbol_exp_retention": 0.40,
        }
        # R1_2sig: 1 项公式信号即使配 NDLD=REVIEW 也不再单独升级为 WATCH
        res_1_low = evaluate_math_signals(one_sig_metrics, ndld_tier="LOW")
        self.assertEqual(res_1_low["signals"], ["SIG_SYMBOL_BLOAT"])
        self.assertEqual(res_1_low["risk_tier"], "CLEAR")
        self.assertFalse(res_1_low["double_resonance"])

        res_1_rev = evaluate_math_signals(one_sig_metrics, ndld_tier="REVIEW")
        self.assertEqual(res_1_rev["risk_tier"], "CLEAR")
        self.assertFalse(res_1_rev["double_resonance"])

        # 严格 >= 2 项公式信号才触发 WATCH，且配合 NDLD>=REVIEW 才形成 double_resonance
        two_sig_metrics = dict(one_sig_metrics, complex_sub_per_1k=9.5)
        res_2_low = evaluate_math_signals(two_sig_metrics, ndld_tier="LOW")
        self.assertEqual(res_2_low["risk_tier"], "WATCH")
        self.assertFalse(res_2_low["double_resonance"])
        self.assertTrue(res_2_low["recommend_method_grounding"])

        res_2_rev = evaluate_math_signals(two_sig_metrics, ndld_tier="REVIEW")
        self.assertEqual(res_2_rev["risk_tier"], "WATCH")
        self.assertTrue(res_2_rev["double_resonance"])
        self.assertTrue(res_2_rev["recommend_method_grounding"])

    def test_sig_chain_bloat_triggers_on_expanding_chains_not_simplifying(self):
        bridge = (
            "In our framework, this intermediate term bridges the latent temporal representation across multiple "
            "prediction horizons while preserving structural consistency over downstream optimization steps and gradient updates."
        )
        expanding_txt = f"""
        1. Method
        L_1 = a = || P_phi(f_theta(x_c), z_t) - f_bar(x_t) ||_2^2  (1)
        {bridge}
        L_2 = b = || Q_psi(g_omega(x_c), z_t) - g_bar(x_t) ||_2^2  (2)
        {bridge}
        L_3 = c = || R_eta(h_zeta(x_c), z_t) - h_bar(x_t) ||_2^2  (3)
        """
        res_exp = analyze_math_fingerprint(raw_text=expanding_txt)
        self.assertGreaterEqual(res_exp["eq_chain_block_cnt"], 3)
        self.assertGreaterEqual(res_exp["chain_step_growth_ratio"], 0.65)
        self.assertIn("SIG_CHAIN_BLOAT", res_exp["signals"])

        simplifying_txt = f"""
        1. Method
        || P_phi(f_theta(x_c), z_t) - f_bar(x_t) ||_2^2 = a_1 = 0  (1)
        {bridge}
        || Q_psi(g_omega(x_c), z_t) - g_bar(x_t) ||_2^2 = b_1 = 0  (2)
        {bridge}
        || R_eta(h_zeta(x_c), z_t) - h_bar(x_t) ||_2^2 = c_1 = 0  (3)
        """
        res_simp = analyze_math_fingerprint(raw_text=simplifying_txt)
        self.assertGreaterEqual(res_simp["eq_chain_block_cnt"], 3)
        self.assertNotIn("SIG_CHAIN_BLOAT", res_simp["signals"])


if __name__ == "__main__":
    unittest.main()
