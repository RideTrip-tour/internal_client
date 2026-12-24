import httpx


class InternalClientError(httpx.HTTPStatusError):
    def __init__(self, message: str, *, response: httpx.Response) -> None:
        super().__init__(message, request=response.request, response=response)

    @property
    def status_code(self) -> int:
        return self.response.status_code
