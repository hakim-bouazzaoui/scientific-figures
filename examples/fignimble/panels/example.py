def draw(fig):
    ax = fig.add_subplot()
    ax.plot([0, 1, 2], [0, 2, 3])
    ax.set(xlabel="Synthetic time", ylabel="Synthetic value")


def bars(fig):
    ax = fig.add_subplot()
    ax.bar(["A", "B", "C"], [1, 2, 3])
    ax.set(ylabel="Synthetic value")
