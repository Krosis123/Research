"""Public configuration and result contracts for the provisional API."""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Bit = Literal[0, 1]
Backend = Literal["native", "direct"]
Seed = Annotated[int, Field(ge=0, lt=2**32)]
State = list[Bit]
JobState = Literal["queued", "running", "cancelling", "succeeded", "failed", "cancelled"]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class ModelConfig(Contract):
    inputs: dict[str, Bit] = Field(default_factory=dict)
    threshold_groups: list[list[str]] = Field(default_factory=list)
    encoding: dict | None = None


class InitialDomain(Contract):
    mode: Literal["sampled"] = "sampled"
    distribution: Literal["uniform", "zero", "boolean", "threshold"] = "uniform"
    proposal_count: int | None = Field(default=None, ge=1, le=256)
    states: list[State] | None = Field(default=None, min_length=1, max_length=256)

    @model_validator(mode="after")
    def validate_domain(self):
        if self.proposal_count is not None and self.states is not None:
            raise ValueError("Supply a proposal count or explicit states")
        if self.states is not None and self.distribution not in ("uniform", "threshold"):
            raise ValueError("Explicit states use the model's declared legal domain")
        return self


class AnalysisConfig(Contract):
    fate_allocation: Literal["mutual", "non_mutual"] = "mutual"
    model: ModelConfig = Field(default_factory=ModelConfig)
    initial_domain: InitialDomain = Field(default_factory=InitialDomain)
    backend: Backend = "native"
    horizon: int = Field(default=256, ge=1, le=4096)
    memory_mib: int = Field(default=128, ge=1, le=4096)
    circuit_budget: int = Field(default=12000, ge=1, le=500000)
    compiler: Literal["auto", "anf"] = "auto"
    seed: Seed = 42
    timeout_seconds: int = Field(default=120, ge=1, le=295)
    verify_transitions: bool = True

    @model_validator(mode="after")
    def validate_execution(self):
        if self.backend == "direct" and self.circuit_budget > 50000:
            raise ValueError("Aer direct accepts at most 50,000 circuit submissions")
        return self


class Perturbation(Contract):
    node: str = Field(min_length=1, max_length=512)
    kind: Literal["knockout", "constitutive_activation"]


class PerturbationConfig(AnalysisConfig):
    perturbations: list[Perturbation] = Field(min_length=1, max_length=16)


class WeightedPAConfig(Contract):
    backend: Literal["weighted_cuda"] = "weighted_cuda"
    noise: float = Field(default=5., ge=0, allow_inf_nan=False)
    degradation: float = Field(default=.001, ge=0, le=1)
    max_steps: int = Field(default=1000, ge=1, le=2000)
    precision: float = Field(default=1e-8, ge=0, allow_inf_nan=False)
    prune: bool = False
    memory_mib: int = Field(default=128, ge=1, le=4096)
    timeout_seconds: int = Field(default=120, ge=1, le=295)
    fate_allocation: Literal["mutual", "non_mutual"] = "mutual"


class Problem(Contract):
    code: str
    message: str
    details: list[dict] | None = None


class ErrorResponse(Contract):
    error: Problem


class Job(Contract):
    job_id: str
    analysis: Literal["da", "perturbation", "pa"]
    status: JobState
    progress: float
    message: str
    created_at: str
    updated_at: str
    error: Problem | None = None


class Attractor(Contract):
    states: list[State]
    cycle_length: int
    sampled_starts: int
    sampled_frequency: float
    verified: bool
    cell_fates: list[str] | None = None


class DAResult(Contract):
    nodes: list[str]
    model_sha256: str
    fixed_inputs: dict[str, Bit]
    attractors: list[Attractor]
    initial_state_proposals: int
    completed_trajectories: int
    unresolved_trajectories: int
    runtime_seconds: float
    backend: Backend
    backend_description: str
    gpu_memory: dict | None
    circuit_statistics: dict
    sampling: dict
    verification: dict
    coverage: dict
    settings: dict
    discovery_status: str
    cell_fate_summary: dict | None = None


class PerturbationResult(Contract):
    baseline: DAResult
    perturbed: DAResult
    applied_perturbations: list[Perturbation]
    comparison: dict


class WeightedPAResult(Contract):
    backend: Literal["weighted_cuda"]
    nodes: list[str]
    model_sha256: str
    model_format: str
    states: list[State]
    probabilities: list[float]
    iterations: int
    converged: bool
    flux_residual_inf: float
    probability_mass: float
    state_space: Literal["full", "explicit", "pruned"]
    runtime_seconds: float
    gpu_pool_reserved_bytes: int
    settings: WeightedPAConfig
    cell_fates: list[list[str]] | None = None
    cell_fate_summary: dict | None = None


class JobResult(Contract):
    job_id: str
    analysis: Literal["da", "perturbation", "pa"]
    result: DAResult | PerturbationResult | WeightedPAResult
