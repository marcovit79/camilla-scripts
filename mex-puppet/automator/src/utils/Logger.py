
class Logger:

  def __init__( self, prompter ):
    self.prompter = prompter

  def debug( self, str ):
    self.prompter.print( str )

  def info( self, str ):
    self.prompter.print( str )

  def warn( self, str ):
    self.prompter.print( str )

  def error( self, str ):
    self.prompter.print( str )

  def fatal( self, str ):
    self.prompter.print( str )
