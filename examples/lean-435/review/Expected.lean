import Init

namespace ReviewedPair

def successor (value : Int) : Int := value + 1

def additionOrder : Prop := ∀ x y : Int, successor x + y = y + (x + 1)

end ReviewedPair
