# MR-generators: GUI init. FreeCAD runs this with exec() inside a method, so it has no __file__ and names defined
# here are NOT visible inside the class below: every import happens inside the class body or its methods.
import FreeCADGui as Gui


class MRGeneratorsWorkbench(Gui.Workbench):
    from mr_generators.icons import icon_path as _icon_path

    MenuText = "MR generators"
    ToolTip = "Parametric model-railroad generators"
    Icon = _icon_path("sash_window.svg")

    def Initialize(self):
        import FreeCADGui

        from mr_generators.sash_window import gui

        names = list(gui.COMMANDS)
        for name, command in gui.COMMANDS.items():
            FreeCADGui.addCommand(name, command)
        self.appendToolbar("Sash windows", names)
        self.appendMenu("Sash windows", names)

    def GetClassName(self):
        return "Gui::PythonWorkbench"


Gui.addWorkbench(MRGeneratorsWorkbench())
