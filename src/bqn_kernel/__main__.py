import sys


def main():
    if sys.argv[1:2] == ["install"]:
        from .install import main as install

        install(sys.argv[2:])
    else:
        from ipykernel.kernelapp import IPKernelApp

        from .kernel import BQNKernel

        IPKernelApp.launch_instance(kernel_class=BQNKernel)


if __name__ == "__main__":
    main()
