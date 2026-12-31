from pydantic import BaseModel


class GpuLockHolder(BaseModel):
    name: str
    # Whether it's the person asking.
    is_you: bool


class ModelSwitch(BaseModel):
    # The id from models.yaml that is loading.
    model_id: str
    # An estimate. 0: it takes longer than usual.
    seconds_left: int


class SwitchRequest(BaseModel):
    model_id: str


class GpuLockStatus(BaseModel):
    # Whether vLLM answers and runs a model we know. False: nothing to lock.
    online: bool
    # The id from models.yaml the GPUs run now.
    model_id: str | None
    # None: free, so anyone can take it.
    holder: GpuLockHolder | None
    # Until it frees itself; the holder's next message starts it over. Seconds and not a time, so
    # a browser whose clock is wrong still counts down correctly. None: free.
    seconds_left: int | None
    # Set while a model loads; no local model can be used until it's done.
    switching: ModelSwitch | None
    # The models the GPUs can switch to. Empty: switching isn't set up, or vLLM is down.
    switchable: list[str]
