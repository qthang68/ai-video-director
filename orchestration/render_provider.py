"""C3 mock-only provider; never accesses a network or paid API."""
from dataclasses import dataclass

@dataclass
class MockRenderProvider:
    fail: bool = False
    calls: int = 0

    def render(self, request: dict) -> bytes:
        self.calls += 1
        if self.fail:
            raise RuntimeError('Mock provider failure')
        return b'MOCK_RENDER_OUTPUT_NOT_A_REAL_MP4'
