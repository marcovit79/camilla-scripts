
class Logger:

  def __init__( self, prompter ):
    self.prompter = prompter

  def _log( self, level, message ):
    emit = getattr( self.prompter, "emit", None )
    if callable( emit ):
      emit( level, str( message ) )
    else:
      self.prompter.print( message )

  def debug( self, message ):
    self._log( "debug", message )

  def info( self, message ):
    self._log( "info", message )

  def warn( self, message ):
    self._log( "warn", message )

  def error( self, message ):
    self._log( "error", message )

  def fatal( self, message ):
    self._log( "fatal", message )
