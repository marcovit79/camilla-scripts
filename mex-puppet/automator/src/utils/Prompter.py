class Prompter:
  
  def __init__(self):
    pass

  def print( self, text ):
    print( text)
  
  def prompt( self, text ):
    self.print( text )
    user_typed = input(">")
    return user_typed
