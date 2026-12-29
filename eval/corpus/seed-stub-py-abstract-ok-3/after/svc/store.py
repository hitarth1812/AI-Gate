import abc


class Store(abc.ABC):
    @abc.abstractmethod
    def read(self, key):
        raise NotImplementedError
