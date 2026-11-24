from fignimble import Figure, Labels, Style

# Synthetic example; not evidence from a study.
fig = Figure(width=180, height=80, style=Style(font="DejaVu Sans", size=8, linewidth=1, labels=Labels(format="{})"), palette={"example": "#0F4D92"}))
fig.panel("panels/example.py", x=5, y=6, w=82, h=65)
fig.panel("panels/example.py", x=93, y=6, w=82, h=65, function="bars")
